"""mesa-adventure: Blocky low-poly 3D exploration, fishing, mining & dungeon sandbox powered by Ursina Engine.

Usage examples:
    python main.py                                    # launch at Red-Rock Mesa sunset in crisp native HD
    python main.py --biome valley --time 11.5         # start in Emerald Valley at noon
    python main.py --biome alpine --time 22.0         # start in Alpine Peaks under starlight
    python main.py --tomb                             # launch directly inside the Sunken Sun Tomb
"""
from __future__ import annotations

import os

# Prevent OpenBLAS from reserving ~480 MB of per-core committed thread buffers for tiny geometry arrays.
os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")

import argparse
import datetime
import math
from types import SimpleNamespace
import random
import time
from pathlib import Path
from typing import TYPE_CHECKING

from ursina import Entity, Text, Ursina, Vec3, application, camera, color, destroy, held_keys, mouse, scene, time as utime, window

from world import farshore_data as farshore
from world.atmosphere import AtmosphereController, install_fixed_lit_shader
from world.mesh_utils import (
    install_idle_entity_skip_fix,
    install_text_font_cache_fix,
    install_texture_del_fix,
    install_unchanged_enabled_skip,
)
from ui.catch_book import CatchBookUI
from ui.cooking_ui import CookingUI
from assets.combat import CombatController
from assets.combat.visuals import CombatVisualManager
from assets.items.pet_catalog import PET_SPEC_BY_ID, pet_spec_for_item_id
from assets.pets.visuals import PetVisual
from core.pets import PetManager, owns_pet_item, roll_familiar_drop
from assets.weapons import weapon_from_inventory_item
from assets.monsters.tomb_bosses import TOMB_BOSS_SPECIES
from assets.monsters import LootChest
from assets.professions.fishing import HABITAT_NAMES, FishingSession
from assets.professions.fishing_visuals import FishingVisuals
from assets.professions.herbalism import HERB_BY_ID, find_nearby_herb, gather_herb_node, tick_herbs
from ui.padlock_widget import close_click_recent
from ui.map_ui import (
    CinderCityMiniMap,
    FullMapOverlay,
    IndoorClockPill,
    OverworldMiniMap,
    TombBlockMiniMap,
    next_map_mode,
)
from ui.inventory_ui import InventoryUI
from ui.discard_confirm_modal import DiscardConfirmModal, DisenchantConfirmModal
from ui.story_note_ui import StoryNoteUI
from ui.letter_ui import LetterUI
from world.story_props import build_story_prop
from ui.side_job_confirm_modal import SideJobConfirmModal
from ui.split_stack_modal import StackSplitModal
from ui.merchant_shop_ui import MerchantDialogUI, MerchantShopUI
from ui.explorer_menu_ui import ExplorerContextMenuUI, ExplorerTradeUI
from ui.npc_context_menu_ui import (
    ROW_COLOR_ACTION,
    ROW_COLOR_ALT,
    ROW_COLOR_LEAVE,
    ROW_COLOR_TALK,
    TXT_COLOR_GOLD,
    TXT_COLOR_LIGHT,
    TXT_COLOR_WARM,
    NpcContextMenuUI,
    NpcMenuOption,
)
from core.explorer_trade import (
    EXPLORER_INTERACT_RADIUS,
    ExplorerTradeSession,
    TownsfolkTrader,
    explorer_level,
    find_nearby_explorer,
    pester_during_cooldown,
    roll_trade_initiation,
    start_trade_cooldown,
    trade_cooldown_remaining,
)
from ui.tavern_lodging_ui import InnLodgingUI, PersonalStashUI, TavernNoticeBoardUI
from assets.magic import ApprenticeBless
from ui.buff_bar_ui import ActiveBuffBarUI, ClericDialogUI, MercenaryHealthBarUI, PlayerHealthBarUI, PlayerSpellAuraVisual, SummonBuffBarsUI
from ui.candlelight import CandlelightOrbVisual
from ui.fortress_ui import ExplorerNotesModalUI, FenceDoorFeeUI, ForestmanTollUI
from core.black_market import (
    CLOSED_LINES as _FENCE_CLOSED_LINES,
    FENCE_FEE_COPPER,
    FENCE_NAME,
    FenceStall,
    FenceTradeSession,
    door_fee_copper,
    knows_the_crew,
    vex_fee_text,
)
from ui.auction_house_ui import AuctionHouseUI
from ui.fort_command_ui import FortCommandUI
from ui.war_table_ui import WarTableUI
from ui.castle_court_ui import CastleCourtUI
from ui.almanac_ui import AlmanacUI, build_almanac_view
from ui.compose_mail_ui import ComposeMailUI
from ui.holdings_ledger_ui import HoldingsLedgerUI
from ui.history_book_ui import HistoryBookUI
from core.action_bar import SLOT_KEYS, SPELL, spell_key
from core.spellbook import spell_id_from_page
from ui.spell_bar_ui import PANEL_W, SpellBarUI
from ui.spellbook_ui import SpellbookUI
from ui.modal_manager import ModalManager
from ui.tab_focus import TabFocus
from ui.game_cursor import GameCursorController
from ui.theme import install_ui_font, wrap_to_width
from ui.thought_bubble import ProfessionThoughtBubble
from core.currency import format_copper, format_copper_long
from assets.items.quest_items import is_quest_item, readable_page
from core import far_shore, story_quests

# `[F]` kinds that target a person who may have story business (see `_open_story_business`).
STORY_NPC_KINDS = ("tavern_npc", "overworld_npc", "shop_hall_npc", "library_npc", "temple_cleric", "castle_npc")
from core.inventory import Inventory, InventoryItem, PendingSplit, split_stack_to_slot
from core.spell_targeting import (
    PendingSpellTarget,
    apply_beneficial_spell_to_monster,
    is_valid_beneficial_target,
    pick_screen_target,
    spell_requires_target_selection,
)
from core.emergence import evaluate_monster_reactions
from core.history import WorldHistory
from core.interactions import INTERIOR_EXIT_KINDS, resolve_contextual_interaction
from core.living_dungeons import DUNGEON_BY_ID, ROGUELIKE_DUNGEONS
from core.player_effects import ActiveSpellEffect, PlayerEffectManager
from core import merc_roster, merc_wages
from core.fish_pond import MAX_STOCK, MIN_STOCK, feedable_items, stockable_fish
from core.inn_stations import INN_STATIONS, STATION_BY_ID
from core.pond_site import POND_CENTER
from core.garden_plot import BED_SITES, COMPOST_POS, SEASON_RENT_COPPER, compostable_items, plantable_herbs
from core.mailbox import MAILBOX_BY_ID, POSTAGE_COPPER
from core.merc_errand import (
    ErrandOption,
    MercErrand,
    auction_claim_summary,
    auction_errand_fee,
    errand_duration,
    errand_fee,
    format_clock,
    in_combat,
    is_outdoors,
    jobs_claim_summary,
    jobs_errand_fee,
    merc_free_bag_slots,
    package_errand_fee,
)
from core.leveling import LevelUpResult, scaled_monster_xp
from core.stats import CharacterStats, compute_character_stats
from core.zone_manager import ZoneRegistry, ZoneSpec, resolve_overworld_map_coords
from assets.professions.mining import MiningSession, find_nearby_deposit, tick_deposits
from assets.professions.mining_visuals import MiningVisuals
from assets.npcs.mmo_sim import MMOSimulator
from assets.npcs.mmo_visuals import MMOVisuals
from assets.npcs.townsfolk import AUCTIONEER_ID, TownsfolkNPC
from core.player import CameraRig, ExplorerController, front_facing_cam_yaw
from core.save_data import DEFAULT_SAVE_PATH, load_profile, save_profile
from core.updater import ManualUpdater, spawn_restarted_game
from world.tomb_dungeon import DIR_OPPOSITE, TombDungeon
from world.tavern_data import TAVERN_ENTRY_SPAWN, TavernWorldData
from world.library_data import LIBRARY_ENTRY_SPAWN, LibraryWorldData
from world.auction_hall_data import HALL_ENTRY_SPAWN, AuctionHallWorldData
from world.shop_hall_data import HALL_ENTRY_SPAWN as SHOP_ENTRY_SPAWN, ShopHallWorldData
from world.shop_sites import SHOP_SITES, SITE_BY_ZONE

from assets.npcs.vendors import week_of as _week_of
from world.temple_data import TEMPLE_ENTRY_SPAWN, TEMPLE_PORTAL_SPAWN, TEMPLE_RESPAWN_SPAWN, TempleWorldData
from world.bell_shrine_data import (
    BELL_SHRINE_ENTRY_SPAWN,
    BELL_SHRINE_FANE_RETURN_SPAWN,
    BellShrineWorldData,
)
from world.fortress_data import FORTRESS_ENTRY_SPAWN, FortressWorldData
from world.castle_garden import in_garden_footprint
from world.castle_data import CASTLE_ENTRY_SPAWN, CATACOMBS_RETURN_SPAWN, CastleWorldData
from core.cinder_life import CinderLife
from world.cinder_city_data import CITY_ENTRY_SPAWN, CinderCityWorldData
from assets.tavern_bar import TavernBarSession
from assets.tavern_dice import TavernDiceSession
from assets.tavern_darts import TavernDartsSession

if TYPE_CHECKING:
    from world.tomb_scene import TombScene
    from world.tavern_scene import TavernScene
    from world.library_scene import LibraryScene
    from world.auction_hall_scene import AuctionHallScene
    from world.shop_hall_scene import ShopHallScene
    from world.temple_scene import TempleScene
    from world.bell_shrine_scene import BellShrineScene
    from world.fortress_scene import FortressScene
    from world.castle_scene import CastleScene
    from world.cinder_city_scene import CinderCityScene
    from world.tavern_bar_visuals import TavernBarVisuals
    from world.tavern_dice_visuals import TavernDiceVisuals
    from world.tavern_cards_visuals import TavernCardsVisuals
    from world.tavern_darts_visuals import TavernDartsVisuals
from world.overworld_data import (
    BIOME_DISPLAY_NAMES,
    CASTLE_EXTERIOR_CENTER,
    CAVERNS_RETURN_SPAWN,
    CHAPEL_RETURN_SPAWN,
    VALOR_RETURN_SPAWN,
    FAST_TRAVEL_SPOTS,
    START_SPOTS,
    VOYAGE_SPOTS,
    GROTTO_RETURN_SPAWN,
    KEEP_RETURN_SPAWN,
    ASTRAL_RETURN_SPAWN,
    TAVERN_RETURN_SPAWN,
    TOMB_RETURN_SPAWN,
    OSSUARY_RETURN_SPAWN,
    WorldData,
    dominant_biome,
)
from world.overworld_scene import WorldScene
from world.season_palette import shelter_for_season
from core.diagnostics import note_swallowed


TIME_PRESETS = [
    (6.8, "Golden Dawn"),
    (11.8, "High Noon"),
    (17.5, "Mesa Sunset"),
    (22.2, "Starlit Night"),
]

SAVE_MIN_INTERVAL_S: float = 1.0  # `persist` writes at most this often; see `MesaUrsinaApp.persist`
WATER_WALK_WARN_S = 15.0  # how long before it ends a Water Walking spell starts to sink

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
  Ctrl + LMB             Target & cast equipped staff/wand/mace spell charge
  RMB on action bar      Aim that spell: LMB a target (RMB / Esc cancels)
  Z                      Sheath / Unsheath weapon (inn patrons react if drawn indoors!)
  F                      Interact (Fish, Mine Ore, Gather Herbs, Enter/Exit Dungeons)
  B                      Pitch an Explorer Camp (or press near your own camp to pack it up)
  M                      Cycle Map (Minimap -> Full Map [click to fast travel] -> Zone & Time -> Off)
  Tab                    Cycle tabs in the last-used tabbed window (yours by default)
  C                      Open Catch Book (3D Fishing, Mining & Herbalism journal)
  I                      Open / close Inventory (25-slot grid; click or drag items)
  L  /  1 - 9, 0         Open Spellbook / use an action bar spell or item
  G                      Cycle Chat (Compact -> Expanded -> Off)
  Left / Right / RMB     Orbit camera (or spin 3D preview in Catch Book)
  Up / Down              Tilt camera pitch (or browse Catch Book)
  + / - / Scroll Wheel   Zoom camera in / out
  V                      Re-frame camera (indoors: clear view of the whole room)
  N / T                  Cycle sky preset / Toggle day-night clock speed
  P                      Save PNG screenshot
  X                      Toggle enemy health bars (saved automatically)
  F2                     Toggle sun shadows (saved; off raises the frame rate)
  F5                     Check for game updates (git pull) & restart if updated
  F8                     Quick-restart game process (local dev reload)
  H                      Open Realm Almanac & Homestead Tracker
  ? / /                  Toggle Controls overlay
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
        """Load the save and build the world, player, systems and UI, then enter whatever zone the arguments ask for."""
        install_fixed_lit_shader()
        install_ui_font()
        install_text_font_cache_fix()
        install_idle_entity_skip_fix()
        install_unchanged_enabled_skip()

        self.args = args
        self.save_path: Path | None = None if args.no_save else DEFAULT_SAVE_PATH
        self.profile = load_profile(self.save_path)
        self._save_pending = False
        self._last_save_at = float("-inf")
        self.profile.get_profession("fishing")
        self.profile.get_profession("mining")
        self.profile.get_profession("herbalism")
        self.profile.get_profession("cooking")
        self.profile.get_profession("alchemy")

        # 1. Overworld + lazy 25-Room Roguelike Dungeons & interior scenes (built on entry, unloaded on exit)
        spot = START_SPOTS.get(args.biome, START_SPOTS["valley"])
        self.world_data = WorldData()
        # Kills from earlier sessions stay dead until their respawn ticket comes due.
        self.profile.emergence.ecology.bind_roster(self.world_data.monsters)
        self.world_scene = WorldScene(self.world_data, initial_pos=(spot.x, spot.z))
        from world.cinder_marks_visuals import CinderMarksVisual
        from world.living_marks_visuals import LivingMarksVisual
        from world.overworld_data import sample_terrain_height

        self.living_marks = LivingMarksVisual(self.world_scene.root, sample_terrain_height, self.world_data)
        self.cinder_marks = CinderMarksVisual(self.world_scene.root, sample_terrain_height, self.world_data)
        self._sync_inn_stations()
        self._sync_frontier_outposts()
        self._base_tomb_seed = getattr(args, "tomb_seed", None)
        self._dungeons: dict[str, TombDungeon] = {}
        self.tomb_dungeon: TombDungeon | None = None
        self.active_dungeon_theme: str = "sun_tomb"
        self._tomb_scene: TombScene | None = None
        self.tavern_data = TavernWorldData()
        self.tavern_data.emergence = self.profile.emergence
        self.tavern_data.sync_lodging_from_profile(
            self.profile.owned_tavern_room,
            self.profile.no_vacancy_hours_remaining,
            self.profile.rented_tavern_room,
            self.profile.rented_tavern_hours_remaining,
        )
        self.tavern_data.sync_visiting_explorer()
        self.tavern_dice = TavernDiceSession()
        self.tavern_dice_vis: TavernDiceVisuals | None = None
        self.tavern_cards_vis: TavernCardsVisuals | None = None
        self._tavern_cards_seated_npc: bool = False
        self._overworld_cards_explorer: tuple | None = None
        self._cards_hid_combat_vis: bool = False
        self._overworld_cards_hidden_npcs: list = []
        self._townsfolk_traders: dict[str, TownsfolkTrader] = {}
        self.tavern_bar = TavernBarSession()
        self.tavern_bar_vis: TavernBarVisuals | None = None
        self.tavern_darts = TavernDartsSession()
        self.tavern_darts_vis: TavernDartsVisuals | None = None
        self.library_data = LibraryWorldData()
        self.temple_data = TempleWorldData()
        self.auction_hall_data = AuctionHallWorldData()
        from assets.npcs.townsfolk import make_shop_keepers

        self.shop_keepers = make_shop_keepers()
        self.shop_hall_data: dict[str, ShopHallWorldData] = {
            site.zone_id: ShopHallWorldData(site, self.shop_keepers[site.key]) for site in SHOP_SITES
        }
        self.fortress_data = FortressWorldData()
        self.bell_shrine_data = BellShrineWorldData()
        self.castle_data = CastleWorldData()
        self._castle_room_lbl: str = ""
        self.cinder_city_data = CinderCityWorldData()
        self.cinder_life = CinderLife(self)
        self._cinder_city_district_lbl: str = ""
        self.cinder_city_map_mode: str = "minimap"  # "off" | "minimap" | "full" | "clock"
        self.current_zone: str = "overworld"  # "overworld" | "tomb" | "tavern" | "library" | "temple" | "fortress" | "bell_shrine" | "castle"

        self.atmo = AtmosphereController(self.world_data.campfires, self.world_data.shrine_lights)
        self.atmo.set_shadows(self.profile.sun_shadows)

        # 2. Explorer + Multi-mode camera
        self.player = ExplorerController(self.world_data, start_biome=args.biome)
        self.cam_rig = CameraRig(yaw_deg=spot.cam_yaw_deg, mode=args.camera)
        self.cam_rig.snap_to(self.player, yaw_deg=spot.cam_yaw_deg)
        self._zoom_before_voyage: float = self.cam_rig.target_zoom
        if args.biome == "farshore":
            self._frame_landfall()

        # 3. Modular Professions (Fishing + Mining) + Combat + 3D Catch Book + Simulated MMO Commons
        self.fishing = FishingSession()
        self._pond_rod_tier = 1  # rod used for the current pond cast
        self.fishing_vis = FishingVisuals()
        self.mining = MiningSession()
        self.mining_vis = MiningVisuals()
        self.combat = CombatController(inventory=self.profile.inventory)
        self.combat_vis = CombatVisualManager()
        self._sync_equipped_gear()
        # Restore persisted NPC purses (e.g., Master Garrick's 100 silver starting purse)
        # Live NPC market: merchants' real purses join the background trade sim (baseline = their default purse),
        # and vendor prices follow the market's per-good price index.
        from core.economy import set_price_index_provider

        market = self.profile.emergence.market
        trading_npcs = [*getattr(self.world_data, "overworld_npcs", ()), *self.castle_data.merchants, *self.shop_keepers.values()]
        for npc in trading_npcs:
            if npc.purse.total_copper > 0:
                market.bind_purse(npc.npc_id, npc.purse)
        from core.far_shore_life import is_far_good

        def _frontier_adjusted_price_index(item) -> float:
            base = self.profile.emergence.item_market.price_multiplier_for_item(item)
            fo_mult = self.profile.emergence.frontier_outposts.frontline_effects().vendor_price_mult
            if is_far_good(item):
                em = self.profile.emergence
                base *= em.far_shore_sim.maritime_export_mult(factions=em.factions)
            return base * fo_mult

        set_price_index_provider(_frontier_adjusted_price_index)
        from assets.npcs import vendors as _vendors
        from core.economy import set_vendor_factor_provider

        set_vendor_factor_provider(_vendors.price_factors)
        _vendors.set_consignment_hooks(
            lambda vid: self.profile.emergence.item_market.auction.vendor_finds.get(vid, []),
            lambda vid, iid: self.profile.emergence.item_market.auction.vendor_sold(vid, iid),
        )
        self._guild_rank_cache: tuple[int, dict[str, int]] = (-1, {})
        _vendors.set_guild_rank_provider(self._guild_ranks)
        from core.ecology import set_active_ecology
        from core.astral import set_active_astral
        from core.guilds import set_active_guilds
        from core.living_dungeons import set_active_living_dungeons
        from core.weather_fronts import set_active_weather_fronts
        from core.cinder_wards import set_active_wards

        set_active_ecology(self.profile.emergence.ecology)
        set_active_astral(self.profile.emergence.astral)
        set_active_guilds(self.profile.emergence.guilds)
        set_active_living_dungeons(self.profile.emergence.living_dungeons)
        set_active_weather_fronts(self.profile.emergence.weather_fronts)
        set_active_wards(lambda: self.profile.emergence.cinder_wards)
        self.combat.area_chest_bonus = self.cinder_life.chest_bonus
        self.world_data.cinder_infirmary = self.cinder_life.infirmary_near
        self.combat.emergence = self.profile.emergence
        for npc in trading_npcs:
            if npc.npc_id in self.profile.npc_purses:
                npc.purse.total_copper = max(0, int(self.profile.npc_purses[npc.npc_id]))
        self.catch_book = CatchBookUI(self.profile)
        self.inventory_ui = InventoryUI(
            self.profile.inventory,
            currency=self.profile.currency,
            on_changed=self.persist,
            on_equip=self._on_inventory_equip,
            on_consume=self._on_inventory_consume,
            on_use_charge=self._on_inventory_use_charge,
            on_drop_outside=self._on_inventory_drop_outside,
            on_double_click_override=self._on_inventory_double_click_override,
            on_spend_stat_point=self._on_spend_stat_point,
        )
        self._cooking_pre_inv_open: bool = False
        self.cooking_ui = CookingUI(
            self.profile,
            on_inventory_changed=self._on_cooking_inventory_changed,
            on_status=lambda msg: self.set_toast(msg, 3.2),
            on_closed=self._on_cooking_closed,
            on_crafted=self._on_craft_completed,
        )
        self.inn_lodging_ui = InnLodgingUI()
        self.stash_ui = PersonalStashUI(
            self.profile.inventory,
            self.profile.inn_stash,
            on_changed=self._on_stash_changed,
        )
        self.notice_board_ui = TavernNoticeBoardUI(on_select_slot=self._handle_notice_board_slot)
        self._history_pre_inv_open: bool = False
        self.history_book_ui = HistoryBookUI(on_close=self._on_history_book_closed)
        self.auction_ui = AuctionHouseUI()
        self._auction_event_timer: float = 0.0
        # Warden's Charter fort window and the Ledger of Holdings (passive income), see `_open_fort_command`.
        self.fort_command_ui = FortCommandUI(on_action=self._on_fort_action)
        self.war_table_ui = WarTableUI(on_leave=self._on_war_table_closed)
        self._war_table_site: str = ""
        self._war_table_serial: int = 0
        self._raid_site: str = ""  # chartered fort whose raid is on the War Table right now
        self.holdings_ui = HoldingsLedgerUI(on_action=self._on_holdings_action)
        self.castle_court_ui = CastleCourtUI(on_action=self._on_castle_action)
        self._holdings_editable: tuple[str, ...] = ()
        self._holdings_event_timer: float = 0.0
        self.inventory_ui.on_open_chronicle = self._open_chronicle_from_inventory
        self.inventory_ui.on_use_pet = self._on_use_pet_item
        # Cosmetic familiar (never a monster/companion; see core/pets.py). Restored lazily in `_update_pet`.
        self.pets = PetManager()
        self._pet_vis: PetVisual | None = None
        self._pet_restored: bool = False
        self._pet_check_timer: float = 0.0
        self.player_effects = PlayerEffectManager()
        from assets.professions.core import set_shiny_bonus_provider

        set_shiny_bonus_provider(self.player_effects.total_shiny_bonus)  # Alchemy luck potions
        self.quest_log = self.profile.quest_log
        self.quest_log.pack = self.profile.inventory
        self.quest_log.stash = self.profile.inn_stash
        self._story_props: dict[str, tuple] = {}  # site -> (entity, x, y, z)
        self._story_sites: list[tuple] = []  # pickups in the current zone, for `[F]`
        self._story_skip_npc: str = ""
        self.profile.emergence.ensure_notices(self.quest_log)
        self.inventory_ui.player_effects = self.player_effects
        self.inventory_ui.quest_log = self.quest_log
        self.buff_bar_ui = ActiveBuffBarUI()
        self.player_aura_vis = PlayerSpellAuraVisual()
        self.candlelight_vis = CandlelightOrbVisual()
        self._pending_spell_target: PendingSpellTarget | None = None
        self.game_cursor = GameCursorController()
        self.game_cursor.set_mode("default", force=True)
        self._sync_character_stats()
        self.cleric_dialog_ui = ClericDialogUI(
            on_bless=self._cast_cleric_blessing,
            on_talk=self._talk_to_cleric,
            on_revive=self._open_revive_menu,
        )
        self._active_merchant = None
        self._inv_pre_shop_state: tuple[bool, float, float] | None = None
        self.merchant_dialog_ui = MerchantDialogUI(
            on_browse=self._open_active_merchant_shop,
            on_talk=self._talk_to_active_merchant,
            on_recharge=self._recharge_active_merchant_staves,
            on_order=self._handle_active_merchant_order,
            on_bounty=self._handle_active_merchant_bounty,
            order_label_fn=self._merchant_order_label,
            bounty_label_fn=self._merchant_bounty_label,
            on_service=self._handle_active_merchant_service,
            service_labels_fn=self._merchant_service_labels,
        )
        self.merchant_shop_ui = MerchantShopUI(
            self.profile.inventory,
            self.profile.currency,
            on_purchased=self._on_merchant_item_purchased,
            on_sold=self._on_merchant_item_sold,
            on_error=lambda msg: self.set_toast(msg, 3.0),
            on_close=self._on_merchant_shop_closed,
        )
        self.fortress_notes_ui = ExplorerNotesModalUI()
        self.forestman_toll_ui = ForestmanTollUI(
            on_pay=self._pay_forestman_toll,
            on_refuse=self._refuse_forestman_toll,
        )
        self.fence_fee_ui = FenceDoorFeeUI(
            FENCE_FEE_COPPER,
            on_pay=self._pay_fence_fee,
            on_refuse=self._refuse_fence_fee,
        )
        self._last_toll_until: float = 0.0
        self._toll_demander_id: str | None = None
        self._was_campfire_resting: bool = False
        self.well_rested_until: float = 0.0
        self.full_map = FullMapOverlay()
        self.full_map.on_close = self.toggle_full_map

        # Centralized Zone Registry & Modal Manager (lazy interior scene build + unload on exit)
        self.zones = ZoneRegistry()
        self.zones.register(ZoneSpec("overworld", self.world_data, self.world_scene, is_safe_zone=False))
        self.zones.register(
            ZoneSpec(
                "tomb",
                None,
                scene_factory=self._build_tomb_scene,
                unload_on_exit=False,
                is_safe_zone=False,
            )
        )
        self.zones.register(
            ZoneSpec(
                "tavern",
                self.tavern_data,
                scene_factory=self._build_tavern_scene,
                unload_on_exit=True,
                on_unload=self._on_unload_tavern,
                is_safe_zone=True,
                entry_spawn=TAVERN_ENTRY_SPAWN,
                exit_pos_fn=lambda: TAVERN_RETURN_SPAWN,
                landmark_id="valley_tavern",
                exit_toast="Stepped back outside into Emerald Valley",
                loading_label="Loading The Pinecrest Inn...",
                display_name="The Pinecrest Inn",
                on_enter=self._on_enter_tavern,
                on_exit=self._on_exit_tavern,
            )
        )
        self.zones.register(
            ZoneSpec(
                "library",
                self.library_data,
                scene_factory=self._build_library_scene,
                unload_on_exit=True,
                is_safe_zone=True,
                entry_spawn=LIBRARY_ENTRY_SPAWN,
                exit_pos_fn=self.world_data.library_exit_pos,
                landmark_id="crownwatch_library",
                enter_toast="Welcome to Crownwatch Library — Approach the central lectern to read the Chronicle!",
                exit_toast="Stepped back outside into Crownwatch Village",
                history_entry="You entered Crownwatch Library.",
                loading_label="Loading Crownwatch Library...",
                display_name="Crownwatch Library",
                sun_rgb=(236, 212, 174),
                ambient_rgb=(158, 138, 114),
            )
        )
        self.zones.register(
            ZoneSpec(
                "auction_hall",
                self.auction_hall_data,
                scene_factory=self._build_auction_hall_scene,
                unload_on_exit=True,
                is_safe_zone=True,
                entry_spawn=HALL_ENTRY_SPAWN,
                exit_pos_fn=self.world_data.auction_house_exit_pos,
                landmark_id="crownwatch_auction_house",
                exit_toast="Stepped back outside into Crownwatch Village",
                history_entry="You entered the Crownwatch Auction House.",
                loading_label="Loading the Auction House...",
                display_name="Auction House",
                sun_rgb=(240, 214, 170),
                ambient_rgb=(160, 138, 112),
            )
        )
        for _site in SHOP_SITES:
            self.zones.register(
                ZoneSpec(
                    _site.zone_id,
                    self.shop_hall_data[_site.zone_id],
                    scene_factory=(lambda zid=_site.zone_id: self._build_shop_hall_scene(zid)),
                    unload_on_exit=True,
                    is_safe_zone=True,
                    entry_spawn=SHOP_ENTRY_SPAWN,
                    exit_pos_fn=(lambda key=_site.key: self.world_data.shop_exit_pos(key)),
                    landmark_id=_site.landmark_id,
                    exit_toast="Stepped back outside",
                    history_entry=f"You visited {_site.name}.",
                    loading_label=f"Loading {_site.name}...",
                    display_name=_site.name,
                    sun_rgb=(240, 214, 170),
                    ambient_rgb=(160, 138, 112),
                )
            )
        self.zones.register(
            ZoneSpec(
                "temple",
                self.temple_data,
                scene_factory=self._build_temple_scene,
                unload_on_exit=True,
                is_safe_zone=True,
                entry_spawn=TEMPLE_ENTRY_SPAWN,
                exit_pos_fn=self.world_data.temple_exit_pos,
                landmark_id="crownwatch_temple",
                exit_toast="Stepped back outside into Crownwatch Village",
                history_entry="You entered Crownwatch Temple.",
                loading_label="Loading Crownwatch Temple...",
                display_name="Crownwatch Temple",
                sun_rgb=(226, 236, 252),
                ambient_rgb=(154, 166, 188),
            )
        )
        self.zones.register(
            ZoneSpec(
                "fortress",
                self.fortress_data,
                scene_factory=self._build_fortress_scene,
                unload_on_exit=True,
                is_safe_zone=True,
                entry_spawn=FORTRESS_ENTRY_SPAWN,
                exit_pos_fn=self.world_data.fortress_exit_pos,
                landmark_id="dark_forest_fortress",
                enter_toast="Inside Hollow Tree Fortress — Inspect the Explorer Notes or Forestmen Chest!",
                exit_toast="Stepped back outside into the Dark Forest",
                history_entry="You entered the Hollow Tree Fortress in Dark Forest.",
                loading_label="Loading Hollow Tree Fortress...",
                display_name="Hollow Tree Fortress",
                sun_rgb=(236, 206, 156),
                ambient_rgb=(142, 130, 112),
            )
        )
        self.zones.register(
            ZoneSpec(
                "bell_shrine",
                self.bell_shrine_data,
                scene_factory=self._build_bell_shrine_scene,
                unload_on_exit=True,
                is_safe_zone=True,
                entry_spawn=BELL_SHRINE_ENTRY_SPAWN,
                exit_pos_fn=self.world_data.bell_shrine_exit_pos,
                landmark_id="fen_bell_shrine",
                enter_toast="Inside the Sunken Bell-Shrine",
                exit_toast="Stepped back outside into Lantern Fen",
                history_entry="You entered the Sunken Bell-Shrine in Lantern Fen.",
                loading_label="Loading Sunken Bell-Shrine...",
                display_name="Sunken Bell-Shrine",
                on_exit=self.bell_shrine_data.reset_to_upper,
            )
        )
        self.zones.register(
            ZoneSpec(
                "castle",
                self.castle_data,
                scene_factory=self._build_castle_scene,
                unload_on_exit=True,
                is_safe_zone=True,
                entry_spawn=CASTLE_ENTRY_SPAWN,
                exit_pos_fn=self.world_data.castle_exit_pos,
                landmark_id="crownwatch_castle",
                enter_toast="Inside Crownwatch Castle",
                exit_toast="Stepped back outside into Crownwatch Village",
                history_entry="You entered Crownwatch Castle.",
                loading_label="Loading Crownwatch Castle...",
                display_name="Crownwatch Castle",
                on_enter=self._on_enter_castle,
            )
        )
        self.zones.register(
            ZoneSpec(
                "cinder_city",
                self.cinder_city_data,
                scene_factory=self._build_cinder_city_scene,
                unload_on_exit=True,
                is_safe_zone=False,
                entry_spawn=CITY_ENTRY_SPAWN,
                exit_pos_fn=self.world_data.cinder_ritual_exit_pos,
                enter_toast="Old Cinderstead — The Cursed Ward",
                exit_toast="Returned to Malachi & Silas at Cinderstead Outskirts",
                history_entry="You stepped through Malachi & Silas's occult ritual into Old Cinderstead.",
                loading_label="Channeling Wyrdstone Ritual...",
                on_enter=self._on_enter_cinder_city,
                on_exit=self._on_exit_cinder_city,
            )
        )

        self.modals = ModalManager()
        self.modals.register("catch_book", self.catch_book, close_on_zone_change=False)
        self.cooking_ui.brew_bonus_getter = lambda: self.profile.emergence.brew_quintessence_bonus(dominant_biome(self.player.x, self.player.z))
        self.modals.register("cooking", self.cooking_ui, close_on_zone_change=True, is_item_window=True)
        self.modals.register("full_map", self.full_map, close_on_zone_change=True)
        self.modals.register("tavern_dice", self.tavern_dice, close_on_zone_change=False)
        self.modals.register(
            "tavern_cards",
            type(
                "_CardsModalProxy",
                (),
                {
                    "is_open": property(lambda _s: self._is_tavern_cards_active()),
                    "close": lambda _s: self.stop_tavern_cards(),
                },
            )(),
            close_on_zone_change=True,
        )
        self.modals.register("tavern_bar", self.tavern_bar, close_on_zone_change=False)
        self.modals.register("tavern_darts", self.tavern_darts, close_on_zone_change=False)
        self.modals.register("inn_lodging", self.inn_lodging_ui, close_on_zone_change=True)
        self.modals.register("stash", self.stash_ui, close_on_zone_change=True, is_item_window=True)
        self.modals.register("notice_board", self.notice_board_ui, close_on_zone_change=True)
        self.modals.register("history_book", self.history_book_ui, close_on_zone_change=True)
        self.spellbook_ui = SpellbookUI(
            on_changed=self.persist, on_drag=lambda sid: self.spell_bar_ui.begin_drag(sid)
        )
        self.modals.register("spellbook", self.spellbook_ui, close_on_zone_change=True)
        self.modals.register("auction_house", self.auction_ui, close_on_zone_change=True, is_item_window=True)
        self.modals.register("fort_command", self.fort_command_ui, close_on_zone_change=True)
        self.modals.register("war_table", self.war_table_ui, close_on_zone_change=True)
        self.modals.register("holdings_ledger", self.holdings_ui, close_on_zone_change=True)
        self.almanac_ui = AlmanacUI(on_action=self._on_almanac_action)
        self.modals.register("almanac", self.almanac_ui, close_on_zone_change=False)
        self.compose_mail_ui = ComposeMailUI(
            on_send=self._send_player_mail,
            virtual_explorers_provider=lambda: self.profile.emergence.virtual_explorers,
        )
        self.modals.register("compose_mail", self.compose_mail_ui, close_on_zone_change=True)
        self.modals.register("castle_court", self.castle_court_ui, close_on_zone_change=True)
        self.modals.register("cleric_dialog", self.cleric_dialog_ui, close_on_zone_change=True)
        self.modals.register("merchant_dialog", self.merchant_dialog_ui, close_on_zone_change=True)
        self.modals.register("merchant_shop", self.merchant_shop_ui, close_on_zone_change=True, is_item_window=True)
        self.modals.register("fortress_notes", self.fortress_notes_ui, close_on_zone_change=True)
        self.modals.register("forestman_toll", self.forestman_toll_ui, close_on_zone_change=True)
        self.modals.register("fence_fee", self.fence_fee_ui, close_on_zone_change=True)
        self.npc_menu_ui = NpcContextMenuUI()
        self.modals.register("npc_menu", self.npc_menu_ui, close_on_zone_change=True)
        from ui.card_game_ui import CardGameUI
        from core.card_catalog import set_card_market_provider, set_card_trade_listener

        set_card_market_provider(self.profile.emergence.card_market.multiplier_for)
        set_card_trade_listener(self.profile.emergence.card_market.note_card_trade)
        self.card_game_ui = CardGameUI(
            get_collection=lambda: self.profile.card_collection,
            get_inventory=lambda: self.profile.inventory,
            get_currency=lambda: self.profile.currency,
            on_status=lambda msg: self.set_toast(msg, 3.0),
            on_persist=self.persist,
            on_result=self._on_card_match_result,
            on_inventory_changed=lambda: self.inventory_ui.refresh(),
            on_rematch=lambda prev: self._start_card_match(
                prev.opponent_id, prev.opponent_name, level=self.profile.level, board_size=prev.board_size
            ),
        )
        self.modals.register("card_game", self.card_game_ui, close_on_zone_change=True)
        self.explorer_menu_ui = ExplorerContextMenuUI(
            on_talk=self._on_explorer_talk,
            on_trade=self._on_explorer_trade,
            on_play_cards=self._on_explorer_play_cards,
            on_wave=self._on_explorer_wave,
            on_close=self._on_explorer_menu_closed,
        )
        self.modals.register(
            "explorer_menu",
            self.explorer_menu_ui,
            blocks_movement=False,
            blocks_chat=False,
            blocks_hint=True,
            close_on_zone_change=True,
        )
        self.explorer_trade_ui = ExplorerTradeUI(
            player_inventory=self.profile.inventory,
            on_trade_changed=lambda: (
                self.inventory_ui.refresh(),
                self.persist(),
            ),
            on_status=lambda msg: self.set_toast(msg, 2.8),
            on_trade_outcome=self._on_explorer_trade_outcome,
            on_close=self._on_explorer_trade_closed,
        )
        self._inv_pre_trade_state: tuple[bool, float, float] | None = None
        self.modals.register("explorer_trade", self.explorer_trade_ui, close_on_zone_change=True, is_item_window=True)

        # Permanent Hireable Mercenary + Recruitment & Companion Inventory UIs
        from assets.monsters.mercenary import Mercenary
        from ui.mercenary_ui import MercenaryHireUI, MercenaryInventoryUI

        self.active_mercenary: Mercenary | None = None
        self._errand: MercErrand | None = None  # mercenary quest turn-in errand (core/merc_errand.py)
        self._errand_ui_accum: float = 0.0
        self._indoor_companions: list = []
        if isinstance(self.profile.mercenary_data, dict):
            self.active_mercenary = Mercenary.from_save_dict(
                self.profile.mercenary_data,
                x=self.player.x - 1.4,
                y=self.player.y,
                z=self.player.z - 1.2,
            )
            if self.active_mercenary is not None and self.active_mercenary.alive:
                saved_errand = MercErrand.from_dict(self.profile.merc_errand, self.active_mercenary)
                if saved_errand is not None:
                    # Mercenary was away on an errand when the game was saved: keep it out of the world.
                    self._errand = saved_errand
                    self.active_mercenary = None
                else:
                    self.world_data.monsters.append(self.active_mercenary)
        self._last_merc_biome: str = dominant_biome(self.player.x, self.player.z)
        self._last_tide_notice: str = ""
        self._water_walk_warned: bool = False
        # Zone-entry mercenary flavor is rolled on arrival but spoken after a short delay (see _schedule_zone_remark).
        self._pending_zone_remark: tuple[float, str, dict] | None = None
        self.mercenary_hire_ui = MercenaryHireUI(
            currency=self.profile.currency,
            get_current_merc=lambda: self.active_mercenary,
            on_hire=self._hire_mercenary_contract,
            get_roster=lambda: self.profile.merc_roster,
        )
        self.modals.register("mercenary_hire", self.mercenary_hire_ui, close_on_zone_change=True)
        self.mercenary_inv_ui = MercenaryInventoryUI(
            player_inventory=self.profile.inventory,
            on_transfer_refresh=lambda: (
                self._sync_equipped_gear(),
                self._sync_mercenary_visual(),
                self.inventory_ui.refresh(),
                self.persist(),
            ),
            on_status=lambda msg: self.set_toast(msg, 2.4),
        )
        self.inventory_ui.on_right_click_transfer = (
            lambda slot_idx: self.explorer_trade_ui.receive_from_player_slot(slot_idx)
            if self.explorer_trade_ui.is_open
            else (
                self.cooking_ui.receive_from_player_slot(slot_idx)
                if self.cooking_ui.is_open
                else (
                    self.mercenary_inv_ui.receive_from_player_slot(slot_idx)
                    if self.mercenary_inv_ui.visible
                    else False
                )
            )
        )
        self.pending_split: PendingSplit | None = None
        self._split_click_suppress_until: float = 0.0
        self._rmb_on_bar: bool = False
        self.split_modal = StackSplitModal(
            on_confirm=self._on_split_modal_confirm,
            on_cancel=self._on_split_modal_cancel,
        )
        self.modals.register("split_stack", self.split_modal, close_on_zone_change=True)
        self.discard_modal = DiscardConfirmModal(
            on_confirm=self._on_discard_confirm,
            on_cancel=self._on_discard_cancel,
        )
        self.modals.register("discard_confirm", self.discard_modal, close_on_zone_change=True)
        self.story_note_ui = StoryNoteUI()
        self.modals.register("story_note", self.story_note_ui, close_on_zone_change=True)
        self.letter_ui = LetterUI()
        self.modals.register("letter", self.letter_ui, close_on_zone_change=True)
        self.inventory_ui.on_read_item = self._read_pack_item
        self.disenchant_modal = DisenchantConfirmModal()
        self.modals.register("disenchant_confirm", self.disenchant_modal, close_on_zone_change=True)
        self.cooking_ui.confirm_modal = self.disenchant_modal
        self.side_job_modal = SideJobConfirmModal()
        self.modals.register("side_job_confirm", self.side_job_modal, close_on_zone_change=True)
        self.mercenary_inv_ui.on_drop_outside = self._on_merc_drop_outside
        self.mercenary_inv_ui.on_errand_select = self._start_errand_by_key
        self.mercenary_inv_ui.on_errands_refresh = self._sync_errand_button
        self.inventory_ui.on_shift_click_slot = self._open_player_split_modal
        self.inventory_ui.on_split_cancel = self._cancel_pending_split
        self.mercenary_inv_ui.on_shift_click_slot = self._open_merc_split_modal
        self.mercenary_inv_ui.on_split_place_slot = self._place_split_in_merc_slot
        self.tab_focus = self._build_tab_focus()
        self.mmo = MMOSimulator(self.world_data)
        self.mmo.emergence = self.profile.emergence
        self._career_rev: int = -1
        self._sync_explorer_careers()
        self.mmo_vis = MMOVisuals(self.mmo)

        # 4. Simulation state
        explicit_time = getattr(args, "time", None)
        self.world_history = WorldHistory(start_hour=17.5 if explicit_time is None else float(explicit_time))
        self.world_history.load_dict(self.profile.world_history)  # day, season and hour carry over
        if explicit_time is not None:
            self.world_history.calendar.sync_hour(float(explicit_time))
        self.time_of_day: float = self.world_history.calendar.hour
        farshore.flats.set_hour(self.time_of_day)
        self.profile.emergence.history = self.world_history
        self._season_preview: str | None = getattr(args, "season", None)
        self._sheltered_critters: list = []
        self._apply_season(immediate=True)
        from assets.npcs import vendors as _vendors_mod

        base_app = getattr(application, "base", None)
        if base_app is not None:  # closing the window saves the date too
            previous_exit = getattr(base_app, "exitFunc", None)

            def _save_on_exit() -> None:
                self.persist(flush=True)
                if previous_exit is not None:
                    previous_exit()

            base_app.exitFunc = _save_on_exit

        _vendors_mod.set_stock_epoch_provider(
            lambda: _vendors_mod.week_of(self.world_history.calendar.year, self.world_history.calendar.day)
        )
        self._jester_week: int = -1
        self._world_boss = None  # the live Ogre Warlord Monster (world event), mirrored from `world_event_sim`
        self._world_event_timer: float = 0.0
        self._blood_requests: list = []  # `core.blood_moon.SpawnRequest`s rolled by the clock, placed in the overworld
        self._world_event_rev: int = -1
        self._far_life_timer: float = 0.0
        self._outpost_skirmishes: dict[str, Any] = {}
        from assets.npcs.fort_crew import FortCrew

        self._fort_crew = FortCrew(self.mmo, self.world_data)
        self._stronghold_timer: float = 0.0
        self._stronghold_mustered: set[tuple[str, int]] = set()  # garrisons already put in the world this visit
        self._beachhead_guard: tuple = ()  # regiments drawn on guard at the Crown's beachhead
        self._landing_won: bool = False  # the ship sails once the War Table is closed
        self._far_alarm: str = ""  # a fort at home is under attack and Orlan has not been asked yet
        self._court_at_port: bool = False
        self._court_at_banner: bool = False
        self._fleet_vis: Any = None  # `HostFleetVisuals`, built when the first fleet sails
        self._wagon_vis: Any = None  # `SupplyWagonVisuals`, built when the first wagon rolls
        self._skirmish_proj_ents: dict[int, Any] = {}
        self.time_speed_idx: int = 0
        self.elapsed: float = 0.0
        self.fps_ema: float = 60.0
        self.show_hud: bool = True
        self.show_help: bool = False
        self.show_exit_confirm: bool = False
        self.overworld_map_mode: str = "off"  # "off" | "minimap" | "full" | "clock"
        self.toast_until: float = 0.0
        self.repo_dir: Path = Path(__file__).resolve().parent
        self.updater = ManualUpdater(self.repo_dir)
        self._pending_restart_timer: float | None = None
        self._portal_pending: float | None = None

        # 5. Crisp native Ursina HUD (camera.ui)
        self._hud_refresh_accum: float = 0.0
        self._hint_refresh_accum: float = 0.0
        self._hud_pos_check_accum: float = 0.0
        self._build_hud()
        self._restore_hud_positions()

        if getattr(args, "tavern", False):
            self.enter_tavern()
        elif getattr(args, "cinder_city", False):
            self.enter_interior("cinder_city")
        elif getattr(args, "astral", False) or getattr(args, "sanctum", False):
            self.enter_tomb(theme="astral_realm")
        elif getattr(args, "grotto", False):
            self.enter_tomb(theme="smugglers_grotto")
        elif getattr(args, "keep", False):
            self.enter_tomb(theme="shattered_keep")
        elif getattr(args, "fane", False):
            self.enter_tomb(theme="desecrated_fane")
        elif getattr(args, "ossuary", False):
            self.enter_tomb(theme="the_ossuary")
        elif getattr(args, "caverns", False):
            self.enter_tomb(theme="echoing_caverns")
        elif getattr(args, "tomb", False):
            self.enter_tomb(theme="sun_tomb")
        elif args.catch_book:
            self.toggle_catch_book()

        if self.profile.load_warning:
            self.set_toast(self.profile.load_warning, 12.0)

    @property
    def is_hud_unobstructed(self) -> bool:
        """True when the HUD is switched on and no full-screen view (help, Catch Book, world map, cards) covers it."""
        return (
            self.show_hud
            and not self.show_help
            and not self.catch_book.is_open
            and not self.full_map.is_open
            and not self.card_game_ui.is_open
            and not self._is_tavern_cards_active()
            and not self.war_table_ui.is_open
        )

    @property
    def is_indoor_safe_zone(self) -> bool:
        """True for peaceful interiors registered as safe zones in `ZoneRegistry`."""
        return self.zones.is_safe_zone(self.current_zone)

    _DUNGEON_SEED_OFFSETS: dict[str, int] = {d.dungeon_id: d.seed_offset for d in ROGUELIKE_DUNGEONS}

    def _get_dungeon(self, theme: str) -> TombDungeon:
        """Lazily generate and cache a 25-room TombDungeon by theme."""
        key = theme if theme in self._DUNGEON_SEED_OFFSETS else "sun_tomb"
        dng = self._dungeons.get(key)
        if dng is None:
            offset = self._DUNGEON_SEED_OFFSETS[key]
            seed = (self._base_tomb_seed + offset) if self._base_tomb_seed is not None else None
            dng = TombDungeon.generate(num_rooms=25, seed=seed, theme=key)
            self._dungeons[key] = dng
        return dng

    def _build_tomb_scene(self) -> TombScene:
        from world.tomb_scene import TombScene

        if self.tomb_dungeon is None:
            self.tomb_dungeon = self._get_dungeon(self.active_dungeon_theme)
        self._tomb_scene = TombScene(self.tomb_dungeon, load_initial=False)
        return self._tomb_scene

    def _build_tavern_scene(self) -> TavernScene:
        from world.tavern_scene import TavernScene
        from world.tavern_bar_visuals import TavernBarVisuals
        from world.tavern_dice_visuals import TavernDiceVisuals
        from world.tavern_darts_visuals import TavernDartsVisuals

        sc = TavernScene(self.tavern_data)
        self.tavern_dice_vis = TavernDiceVisuals(sc.root)
        self._ensure_cards_table_vis()._tavern_root = sc.root
        self.tavern_darts_vis = TavernDartsVisuals(sc.root)
        self.tavern_bar_vis = TavernBarVisuals(sc.root)
        return sc

    def _build_library_scene(self) -> LibraryScene:
        from world.library_scene import LibraryScene

        return LibraryScene(self.library_data)

    def _build_auction_hall_scene(self) -> AuctionHallScene:
        from world.auction_hall_scene import AuctionHallScene

        return AuctionHallScene(self.auction_hall_data)

    def _build_shop_hall_scene(self, zid: str) -> ShopHallScene:
        from world.shop_hall_scene import ShopHallScene

        return ShopHallScene(self.shop_hall_data[zid])

    def _build_temple_scene(self) -> TempleScene:
        from world.temple_scene import TempleScene

        return TempleScene(self.temple_data)

    def _build_fortress_scene(self) -> FortressScene:
        from world.fortress_scene import FortressScene

        return FortressScene(self.fortress_data)

    def _build_bell_shrine_scene(self) -> BellShrineScene:
        from world.bell_shrine_scene import BellShrineScene

        return BellShrineScene(self.bell_shrine_data)

    def _build_castle_scene(self) -> CastleScene:
        from world.castle_scene import CastleScene

        self._apply_castle_seat()
        return CastleScene(self.castle_data)

    def _build_cinder_city_scene(self) -> CinderCityScene:
        from world.cinder_city_scene import CinderCityScene

        self.cinder_life.prepare_city()  # who holds what, and how the tide stands, as of this visit
        return CinderCityScene(self.cinder_city_data)

    def _on_unload_tavern(self) -> None:
        if self.tavern_dice_vis is not None:
            self.tavern_dice_vis.destroy()
            self.tavern_dice_vis = None
        if self.tavern_cards_vis is not None:
            if self._is_tavern_cards_active():
                self.stop_tavern_cards()
            self.tavern_cards_vis._tavern_root = None
        if self.tavern_darts_vis is not None:
            self.tavern_darts_vis.destroy()
            self.tavern_darts_vis = None
        if self.tavern_bar_vis is not None:
            self.tavern_bar_vis.destroy()
            self.tavern_bar_vis = None

    @property
    def tomb_scene(self) -> TombScene:
        return self.zones.get_scene("tomb", create=True)

    @property
    def tavern_scene(self) -> TavernScene | None:
        return self.zones.get_scene("tavern", create=False)

    @property
    def library_scene(self) -> LibraryScene | None:
        return self.zones.get_scene("library", create=False)

    @property
    def auction_hall_scene(self) -> AuctionHallScene | None:
        return self.zones.get_scene("auction_hall", create=False)

    @property
    def temple_scene(self) -> TempleScene | None:
        return self.zones.get_scene("temple", create=False)

    @property
    def fortress_scene(self) -> FortressScene | None:
        return self.zones.get_scene("fortress", create=False)

    @property
    def bell_shrine_scene(self) -> BellShrineScene | None:
        return self.zones.get_scene("bell_shrine", create=False)

    @property
    def castle_scene(self) -> CastleScene | None:
        return self.zones.get_scene("castle", create=False)

    @property
    def cinder_city_scene(self) -> CinderCityScene | None:
        return self.zones.get_scene("cinder_city", create=False)

    def _run_with_loading_indicator(self, label: str, fn):
        """Show a compact on-screen loading indicator pill (no separate screen) while building a lazy scene."""
        root = getattr(self, "_loading_root", None)
        if root is None:
            return fn()
        self._loading_text.text = label
        tw = float(getattr(self._loading_text, "width", 0.0)) * float(self._loading_text.scale_x)
        bw = max(0.32, min(0.68, tw + 0.056))
        self._loading_bg.scale_x = bw
        self._loading_bg.x = 0.86 - bw * 0.5
        self._loading_text.x = self._loading_bg.x
        root.enabled = True
        try:
            from ursina import application

            base = getattr(application, "base", None)
            if (
                base is not None
                and getattr(base, "graphicsEngine", None) is not None
                and getattr(application, "window_type", "onscreen") != "offscreen"
            ):
                base.graphicsEngine.renderFrame()
        except Exception:
            note_swallowed()
        try:
            return fn()
        finally:
            root.enabled = False

    @property
    def active_world(self):
        tomb_w = self._tomb_scene.active_world if self._tomb_scene is not None else None
        return self.zones.active_world(self.current_zone, tomb_active_world=tomb_w)

    @property
    def active_deposits(self):
        if self.current_zone == "tomb":
            return self.tomb_scene.active_spec.ore_deposits
        if self.current_zone == "cinder_city":
            return self.cinder_city_data.ore_deposits
        if self.is_indoor_safe_zone:
            return ()
        return self.world_data.ore_deposits

    @property
    def active_monsters(self):
        if self.current_zone == "tomb":
            return self.tomb_scene.active_spec.monsters
        if self.current_zone == "cinder_city":
            return self.cinder_city_data.monsters
        if self.is_indoor_safe_zone:
            self._indoor_companions[:] = [
                m for m in self._indoor_companions if m is not None and m.alive and not m.removed
            ]
            if (
                self.active_mercenary is not None
                and self.active_mercenary.alive
                and not self.active_mercenary.removed
                and self.active_mercenary not in self._indoor_companions
            ):
                self._indoor_companions.insert(0, self.active_mercenary)
            return self._indoor_companions
        return self.world_data.monsters

    def _apply_season(self, *, immediate: bool = False) -> None:
        """Repaint the overworld and shelter summer critters when the season's look changes."""
        season = self._season_preview or self.world_history.calendar.season
        self.world_scene.set_season(season, immediate=immediate)
        shelter_for_season(self.world_data.monsters, self._sheltered_critters, season)

    def _sync_mercenary_to_active_zone(self) -> None:
        """Keep the active hired mercenary and all living summoned allies zoned alongside the player."""
        from assets.monsters.base import sync_player_allies_to_zone

        source_lists = [self.world_data.monsters, self._indoor_companions, self.cinder_city_data.monsters]
        for dng in self._dungeons.values():
            for rm in getattr(dng, "rooms", ()):
                source_lists.append(rm.monsters)

        if self.current_zone == "tomb":
            dest_list = self.tomb_scene.active_spec.monsters
        elif self.current_zone == "cinder_city":
            dest_list = self.cinder_city_data.monsters
        elif self.is_indoor_safe_zone:
            dest_list = self._indoor_companions
        else:
            dest_list = self.world_data.monsters

        sync_player_allies_to_zone(
            player_x=self.player.x,
            player_z=self.player.z,
            player_y=self.player.y,
            player_facing_deg=self.player.facing_deg,
            dest_world=self.active_world,
            dest_monsters=dest_list,
            source_monster_lists=source_lists,
            explicit_allies=(self.active_mercenary,),
        )

    def _mercenary_zone_label(self) -> str:
        """Return a readable chat zone tag for spoken mercenary dialogue."""
        if self.current_zone == "tavern":
            return "Pinecrest Inn"
        if self.current_zone == "library":
            return "Crownwatch Library"
        if self.current_zone == "auction_hall":
            return "Crownwatch Auction House"
        if self.current_zone in SITE_BY_ZONE:
            return SITE_BY_ZONE[self.current_zone].name
        if self.current_zone == "temple":
            return "Crownwatch Temple"
        if self.current_zone == "fortress":
            return "Hollow Tree"
        if self.current_zone == "bell_shrine":
            return "Bell-Shrine"
        if self.current_zone == "castle":
            return "Crownwatch Castle"
        if self.current_zone == "cinder_city":
            return "Old Cinderstead"
        if self.current_zone == "tomb":
            return getattr(self.tomb_dungeon, "display_name", "Tomb")
        b = dominant_biome(self.player.x, self.player.z)
        return BIOME_DISPLAY_NAMES.get(b, b.title()).split()[0].title()

    def _maybe_mercenary_remark(
        self,
        event_key: str,
        *,
        chance: float = 0.45,
        cooldown_s: float = 11.0,
        force: bool = False,
        ignore_cooldown: bool = False,
    ) -> str | None:
        """Occasionally let the active hired mercenary speak in character (overhead bubble + Dialogue chat)."""
        merc = self.active_mercenary
        if merc is None or not merc.alive or merc.removed:
            return None
        line = merc.maybe_speak(
            event_key,
            self.elapsed,
            chance=chance,
            cooldown_s=cooldown_s,
            force=force,
            ignore_cooldown=ignore_cooldown,
        )
        if not line:
            return None
        if event_key == "town_lay_low" and hasattr(merc, "trigger_town_phase"):
            merc.trigger_town_phase(8.0)
        from assets.monsters.mercenary import MERCENARY_CHAT_RGB

        self.mmo.push_dialogue(merc.name, self._mercenary_zone_label(), line, rgb=MERCENARY_CHAT_RGB)
        return line

    ZONE_REMARK_DELAY_S = (3.0, 7.0)
    ZONE_REMARK_SCALE = 0.5  # zone-entry flavor is rarer than other remarks

    def _schedule_zone_remark(self, event_key: str, *, chance: float, cooldown_s: float = 30.0) -> None:
        """Roll the (scarce) zone-entry remark now; if it passes, speak it a few seconds after arriving."""
        if self.active_mercenary is None:
            self._pending_zone_remark = None
            return
        if random.random() >= chance * self.ZONE_REMARK_SCALE:
            self._pending_zone_remark = None
            return
        due = self.elapsed + random.uniform(*self.ZONE_REMARK_DELAY_S)
        self._pending_zone_remark = (due, event_key, {"chance": 1.0, "cooldown_s": cooldown_s})

    def _update_zone_remark(self) -> None:
        pending = self._pending_zone_remark
        if pending is None or self.elapsed < pending[0]:
            return
        self._pending_zone_remark = None
        self._maybe_mercenary_remark(pending[1], **pending[2])

    # ------------------------------------------------------------------------------------------
    # Mercenary errands (core/merc_errand.py) — unified on the Mercenary sheet's Errands tab ([O])
    # ------------------------------------------------------------------------------------------
    def _leases_due(self) -> list:
        now = self.world_history.calendar.total_hours
        return [lease for lease in (self.profile.garden, self.profile.pond) if lease.rent_due(now)]

    def _build_errand_options(self) -> tuple[str, tuple[int, int, int], list[ErrandOption]]:
        """Build `(status_text, status_rgb, options)` for the Mercenary sheet's Errands tab."""
        merc = self.active_mercenary
        merc_ok = merc is not None and merc.alive and not merc.removed
        errand = self._errand
        if errand is not None and not errand.departing:
            nm = str(getattr(errand.merc, "name", "Mercenary")).split()[0]
            if errand.state == "waiting":
                return f"{nm} is waiting to return - head outdoors.", (246, 206, 108), []
            return f"{nm} is away on an errand ({format_clock(errand.remaining_s)}).", (246, 206, 108), []
        if not merc_ok or (errand is not None and errand.departing):
            return "", (222, 206, 172), []

        if not merc.inventory.active_bag.paper_doll:
            merc.inventory.set_paper_doll(True)

        nm = str(merc.name).split()[0]
        outdoors = is_outdoors(self.current_zone)
        fighting = in_combat(merc, self.world_data.monsters)
        global_block: str | None = None
        if not outdoors:
            global_block = f"Head outdoors to dispatch {nm}."
        elif fighting:
            global_block = f"{nm} can't leave during combat."

        single_opts: list[ErrandOption] = []
        pkg_tasks: list[str] = []
        pkg_quest_count = 0
        pkg_other_units = 0

        ready_quests = [q for q in self.quest_log.ready_to_turn_in() if q.term != "story"]
        if ready_quests:
            q_fee = errand_fee([q.reward_copper for q in ready_quests])
            q_dur = errand_duration(len(ready_quests), kind="quests")
            can_pay = self.profile.currency.can_afford(q_fee)
            ok = global_block is None and can_pay
            sub = global_block or (
                "Not enough coin"
                if not can_pay
                else f"Turn in {len(ready_quests)} quest{'s' if len(ready_quests) != 1 else ''} for rewards & XP (~{format_clock(q_dur)})"
            )
            single_opts.append(
                ErrandOption(
                    key="quests",
                    title="Turn in quests",
                    cost_copper=q_fee,
                    fee_copper=q_fee,
                    subtitle=sub,
                    enabled=ok,
                )
            )
            pkg_tasks.append("quests")
            pkg_quest_count = len(ready_quests)

        ah = self.profile.emergence.item_market.auction
        ah_slots_needed = 0
        if ah.claims:
            ah_copper, ah_items, ah_slots = auction_claim_summary(ah.claims)
            ah_fee = auction_errand_fee(ah.claims)
            if ah_fee > 0:
                ah_slots_needed = ah_slots
                ah_dur = errand_duration(1, kind="auction")
                free_slots = merc_free_bag_slots(merc)
                has_space = free_slots >= ah_slots
                can_pay = self.profile.currency.can_afford(ah_fee)
                ok = global_block is None and has_space and can_pay
                if global_block is not None:
                    sub = global_block
                elif not has_space:
                    sub = f"Needs {ah_slots} free merc bag slot{'s' if ah_slots != 1 else ''} ({free_slots} free)"
                elif not can_pay:
                    sub = "Not enough coin"
                elif ah_copper > 0 and ah_items > 0:
                    sub = f"Collect {format_copper(ah_copper)} & {ah_items} item{'s' if ah_items != 1 else ''} (~{format_clock(ah_dur)})"
                elif ah_items > 0:
                    sub = f"Collect {ah_items} item{'s' if ah_items != 1 else ''} into merc bag (~{format_clock(ah_dur)})"
                else:
                    sub = f"Collect {format_copper(ah_copper)} in auction proceeds (~{format_clock(ah_dur)})"
                single_opts.append(
                    ErrandOption(
                        key="auction",
                        title="Collect from Auction House",
                        cost_copper=ah_fee,
                        fee_copper=ah_fee,
                        subtitle=sub,
                        enabled=ok,
                    )
                )
                pkg_tasks.append("auction")
                pkg_other_units += 1

        em_jobs = self.profile.emergence
        j_orders, j_supply, j_caravan, j_copper, j_slots = jobs_claim_summary(em_jobs.work_orders, em_jobs.caravans)
        j_fee = jobs_errand_fee(em_jobs.work_orders, em_jobs.caravans)
        j_slots_needed = 0
        if j_fee > 0:
            j_slots_needed = j_slots
            j_units = j_orders + j_supply + j_caravan
            j_dur = errand_duration(j_units, kind="jobs")
            free_slots = merc_free_bag_slots(merc)
            has_space = free_slots >= j_slots
            can_pay = self.profile.currency.can_afford(j_fee)
            ok = global_block is None and has_space and can_pay
            job_bits: list[str] = []
            if j_orders > 0:
                job_bits.append(f"{j_orders} commission{'s' if j_orders != 1 else ''}")
            if j_supply > 0:
                job_bits.append("supply run")
            if j_caravan > 0:
                job_bits.append(f"caravan ({format_copper(j_copper)})" if j_copper > 0 else "caravan")
            if global_block is not None:
                sub = global_block
            elif not has_space:
                sub = f"Needs {j_slots} free merc bag slot{'s' if j_slots != 1 else ''} ({free_slots} free)"
            elif not can_pay:
                sub = "Not enough coin"
            else:
                sub = "Collect " + ", ".join(job_bits) + f" (~{format_clock(j_dur)})"
            single_opts.append(
                ErrandOption(
                    key="jobs",
                    title="Collect commissions & runs",
                    cost_copper=j_fee,
                    fee_copper=j_fee,
                    subtitle=sub,
                    enabled=ok,
                )
            )
            pkg_tasks.append("jobs")
            pkg_other_units += j_units

        due_leases = self._leases_due()
        if due_leases:
            rents = [SEASON_RENT_COPPER] * len(due_leases)
            r_fee = errand_fee(rents)
            r_total = sum(rents) + r_fee
            r_dur = errand_duration(1, kind="rent")
            can_pay = self.profile.currency.can_afford(r_total)
            ok = global_block is None and can_pay
            sub = global_block or (
                "Not enough coin"
                if not can_pay
                else f"Pay Bramwell's rent ({format_copper(sum(rents))} + {format_copper(r_fee)} fee, ~{format_clock(r_dur)})"
            )
            single_opts.append(
                ErrandOption(
                    key="rent",
                    title="Pay rent",
                    cost_copper=r_total,
                    fee_copper=r_fee,
                    subtitle=sub,
                    enabled=ok,
                )
            )
            pkg_tasks.append("rent")
            pkg_other_units += 1

        options = list(single_opts)
        if len(single_opts) >= 2:
            pkg_fee = package_errand_fee([o.fee_copper for o in single_opts])
            rent_principal = sum(o.cost_copper - o.fee_copper for o in single_opts)
            pkg_total = rent_principal + pkg_fee
            pkg_dur = errand_duration(
                pkg_quest_count,
                kind="all",
                tasks=tuple(pkg_tasks),
                other_units=pkg_other_units,
            )
            total_slots_needed = ah_slots_needed + j_slots_needed
            free_slots = merc_free_bag_slots(merc)
            bag_space_block = (
                f"Needs {total_slots_needed} free merc bag slot{'s' if total_slots_needed != 1 else ''} ({free_slots} free)"
                if total_slots_needed > free_slots
                else None
            )
            can_pay = self.profile.currency.can_afford(pkg_total)
            ok = global_block is None and bag_space_block is None and can_pay
            if global_block is not None:
                sub = global_block
            elif bag_space_block is not None:
                sub = bag_space_block
            elif not can_pay:
                sub = "Not enough coin"
            else:
                saved = sum(o.fee_copper for o in single_opts) - pkg_fee
                if saved > 0:
                    sub = f"All {len(single_opts)} tasks in one trip (save {format_copper(saved)}, ~{format_clock(pkg_dur)})"
                else:
                    sub = f"All {len(single_opts)} tasks in one trip (~{format_clock(pkg_dur)})"
            options.append(
                ErrandOption(
                    key="all",
                    title="Handle all errands",
                    cost_copper=pkg_total,
                    fee_copper=pkg_fee,
                    subtitle=sub,
                    enabled=ok,
                    is_package=True,
                )
            )

        if global_block is not None:
            status_rgb = (246, 178, 108) if not outdoors else (246, 118, 108)
            return global_block, status_rgb, options
        if options:
            return f"Dispatch {nm} on your behalf for a fee.", (222, 206, 172), options
        return f"{nm} is standing by.", (201, 182, 140), options

    def _sync_errand_button(self) -> None:
        status_text, status_rgb, options = self._build_errand_options()
        self.mercenary_inv_ui.set_errands_state(status_text, options, status_rgb=status_rgb)

    def _start_rent_errand(self) -> None:
        self._start_errand_by_key("rent")

    def _start_merc_errand(self) -> None:
        self._start_errand_by_key("quests")

    def _start_errand_by_key(self, key: str) -> None:
        """Dispatch the mercenary on one errand (`quests`, `auction`, `rent`) or all available (`all`)."""
        merc = self.active_mercenary
        if merc is None or not merc.alive or merc.removed or self._errand is not None:
            self.set_toast("Your mercenary can't run errands right now.", 2.8)
            return
        _st, _rgb, options = self._build_errand_options()
        opt = next((o for o in options if o.key == key), None)
        if opt is None:
            self.set_toast("That errand is not available right now.", 2.8)
            return
        if not opt.enabled:
            self.set_toast(opt.subtitle or "Your mercenary can't run errands right now.", 3.0)
            return

        include = {"quests", "auction", "rent", "jobs"} if key == "all" else {key}
        first = merc.name.split()[0]

        ready_quests = [q for q in self.quest_log.ready_to_turn_in() if q.term != "story"] if "quests" in include else []
        ah = self.profile.emergence.item_market.auction
        has_ah = ("auction" in include) and bool(ah.claims)
        em = self.profile.emergence
        j_orders, j_supply, j_caravan, _j_copper, j_slots = (
            jobs_claim_summary(em.work_orders, em.caravans) if "jobs" in include else (0, 0, 0, 0, 0)
        )
        has_jobs = (j_orders + j_supply + j_caravan) > 0
        due_leases = self._leases_due() if "rent" in include else []

        needed_slots = (auction_claim_summary(ah.claims)[2] if has_ah else 0) + (j_slots if has_jobs else 0)
        if needed_slots > 0:
            free_slots = merc_free_bag_slots(merc)
            if free_slots < needed_slots:
                self.set_toast(
                    f"{first} needs {needed_slots} free bag slot{'s' if needed_slots != 1 else ''} to collect those items.",
                    3.2,
                )
                self._sync_errand_button()
                return

        if not self.profile.currency.can_afford(opt.cost_copper):
            self.set_toast(f"You need {format_copper(opt.cost_copper)} to dispatch {first}.", 3.2)
            self._sync_errand_button()
            return

        tasks: list[str] = []
        quest_units = 0
        other_units = 0
        rent_copper = 0
        if ready_quests:
            tasks.append("quests")
            quest_units += len(ready_quests)
        if has_ah:
            tasks.append("auction")
            other_units += 1
        if has_jobs:
            tasks.append("jobs")
            other_units += j_orders + j_supply + j_caravan
        if due_leases:
            tasks.append("rent")
            other_units += 1
            rent_copper = SEASON_RENT_COPPER * len(due_leases)

        if not tasks:
            self.set_toast("Nothing could be handled right now.", 2.8)
            self._sync_errand_button()
            return

        total_fee = int(opt.fee_copper)
        self.profile.currency.spend(rent_copper + total_fee)
        kind = "all" if (key == "all" and len(tasks) >= 2) else tasks[0]
        errand = MercErrand.start(
            merc,
            quest_units if "quests" in tasks else max(1, other_units),
            total_fee,
            kind=kind,
            tasks=tuple(tasks),
            other_units=other_units if "quests" in tasks else 0,
            rent_copper=rent_copper,
        )
        depart_desc = {
            "quests": "turn in your quests",
            "auction": "collect from the Auction House",
            "jobs": "collect your commissions & runs",
            "rent": "pay Bramwell's rent",
            "all": "handle your errands",
        }.get(kind, "handle your errands")
        note = f"{first} heads out to {depart_desc} ({format_copper(total_fee)} fee)."
        self._send_merc_away(merc, errand, note)

    def _complete_merc_errand_tasks(self, merc, errand: MercErrand) -> list[str]:
        """Execute deferred errand tasks when the mercenary returns and return human-readable outcome notes."""
        outcomes: list[str] = []
        tasks = errand.tasks or (("quests", "auction", "rent", "jobs") if errand.kind == "all" else (errand.kind,))

        if "quests" in tasks:
            ready_quests = [q for q in self.quest_log.ready_to_turn_in() if q.term != "story"]
            if ready_quests:
                em = self.profile.emergence
                turned_rewards: list[int] = []
                xp_total = 0
                for q in ready_quests:
                    reward = int(q.reward_copper)
                    done, _msg, _q = em.turn_in_notice(q.quest_id, self.quest_log, self.profile.currency)
                    if done:
                        turned_rewards.append(reward)
                        xp_total += int(em.last_claimed_xp)
                if turned_rewards:
                    self._award_experience(xp_total, persist=False)
                    n_q = len(turned_rewards)
                    q_total = sum(turned_rewards)
                    parts = [format_copper(q_total)] if q_total > 0 else []
                    if xp_total > 0:
                        parts.append(f"{xp_total} XP")
                    suffix = f" ({', '.join(parts)})" if parts else ""
                    outcomes.append(f"turned in {n_q} quest{'s' if n_q != 1 else ''}{suffix}")

        if "auction" in tasks:
            ah = self.profile.emergence.item_market.auction
            if ah.claims:
                ah_copper, ah_names = ah.collect(lambda it: merc.inventory.add_item(it) is not None)
                if ah_copper > 0:
                    self.profile.currency.add(ah_copper)
                if ah_copper > 0 or ah_names:
                    ah_parts: list[str] = []
                    if ah_copper > 0:
                        ah_parts.append(format_copper(ah_copper))
                    if ah_names:
                        ah_parts.append(f"{len(ah_names)} item{'s' if len(ah_names) != 1 else ''}")
                    outcomes.append("collected " + " & ".join(ah_parts) + " from the Auction House")

        if "jobs" in tasks:
            em = self.profile.emergence
            collected_orders = 0
            for order in list(em.work_orders.orders):
                if order.status == "ready":
                    ok_o, _omsg, _oit = em.work_orders.collect_order(order.shop_id, merc.inventory)
                    if ok_o:
                        collected_orders += 1

            job_parts: list[str] = []
            if collected_orders > 0:
                job_parts.append(f"{collected_orders} commission{'s' if collected_orders != 1 else ''}")

            sr = em.caravans.supply_run
            if sr is not None and sr.status == "ready":
                ok_sr, _smsg = em.caravans.collect("supply", merc.inventory, self.profile.currency)
                if ok_sr:
                    job_parts.append("supply run")

            cv = em.caravans.caravan
            if cv is not None and cv.status == "ready":
                cv_pay = int(cv.payout_copper)
                ok_cv, _cmsg = em.caravans.collect("caravan", merc.inventory, self.profile.currency)
                if ok_cv:
                    job_parts.append(f"caravan ({format_copper(cv_pay)})" if cv_pay > 0 else "caravan")

            if job_parts:
                outcomes.append("collected " + ", ".join(job_parts))

        if "rent" in tasks:
            from core.currency import Currency

            carried = Currency(errand.rent_copper)
            due_leases = self._leases_due()
            paid_count = 0
            for lease in due_leases:
                ok_r, _rmsg = lease.pay_rent(carried, self.world_history.calendar.total_hours)
                if ok_r:
                    paid_count += 1
            if carried.total_copper > 0:
                self.profile.currency.add(carried.total_copper)
            if paid_count > 0:
                outcomes.append("paid Bramwell's rent")

        return outcomes

    def _send_merc_away(self, merc, errand: MercErrand, note: str) -> None:
        if self.mercenary_inv_ui.visible:
            self.toggle_mercenary_inventory()
        self._errand = errand
        merc.speech_text = "Be right back..."
        merc.speech_until = self.elapsed + 4.0
        from assets.monsters.mercenary import MERCENARY_CHAT_RGB

        self.mmo.push_dialogue(merc.name, self._mercenary_zone_label(), "Be right back...", rgb=MERCENARY_CHAT_RGB)
        self.mmo.push_combat(note, rgb=(246, 206, 108))
        self.set_toast(note, 3.6)
        self.persist()
        self.inventory_ui.refresh_currency()
        self._refresh_quest_log_ui()
        self._sync_errand_button()

    def _detach_mercenary_from_world(self, merc) -> None:
        lists = [self.world_data.monsters, self._indoor_companions]
        for dng in self._dungeons.values():
            for rm in getattr(dng, "rooms", ()):
                lists.append(rm.monsters)
        if self.current_zone == "tomb":
            lists.append(self.tomb_scene.active_spec.monsters)
        for lst in lists:
            while merc in lst:
                lst.remove(merc)

    def _update_merc_errand(self, dt: float) -> None:
        errand = self._errand
        if self.mercenary_inv_ui.visible:
            self._errand_ui_accum += dt
            if self._errand_ui_accum >= 0.25:
                self._errand_ui_accum = 0.0
                self._sync_errand_button()
        if errand is None:
            return
        merc = errand.merc
        if errand.merc_in_world and (merc is None or not merc.alive or merc.removed):
            if errand.state == "leaving" and not errand.departing:
                refund = int(errand.fee) + int(errand.rent_copper)
                if refund > 0:
                    self.profile.currency.add(refund)
                    self.inventory_ui.refresh_currency()
            self._errand = None  # mercenary fell while fading out/in
            if merc is not None and not merc.alive:
                self._on_merc_fallen(merc)
            else:
                self.persist()
            return
        event = errand.tick(dt, self.current_zone)
        if errand.merc_in_world:
            merc.errand_fade = errand.fade_scale
        if event == "gone":
            merc.errand_fade = 1.0
            self._detach_mercenary_from_world(merc)
            if self.active_mercenary is merc:
                self.active_mercenary = None
            if errand.departing:
                self._errand = None  # unpaid: gone until re-hired from Captain Vane
            self.persist()
            self._sync_errand_button()
        elif event == "return":
            from assets.monsters.base import formation_spots
            from core.steering import place_beside, resolver

            px, pz = self.player.x, self.player.z
            merc.x, merc.z = place_beside(
                resolver(self.active_world, self.player.y), px, pz,
                [(px - 1.4, pz - 1.2), *formation_spots(px, pz, 0)], merc.collision_radius)
            merc.y = self.player.y
            merc.vx = 0.0
            merc.vz = 0.0
            merc.errand_fade = errand.fade_scale
            self.active_mercenary = merc
            if merc not in self.world_data.monsters:
                self.world_data.monsters.append(merc)
            first = merc.name.split()[0]
            outcomes = self._complete_merc_errand_tasks(merc, errand)
            if outcomes:
                summary = f"{first} returned: " + "; ".join(outcomes) + "."
                self.set_toast(summary, 3.8)
                self.mmo.push_combat(summary, rgb=(142, 242, 168))
            else:
                self.set_toast(f"{first} is back from the errand.", 3.0)
                task = errand.return_task_text()
                self.mmo.push_combat(f"{first} returns from {task}.", rgb=(142, 242, 168))
            self.mmo.push_dialogue(merc.name, self._mercenary_zone_label(), "All squared away. Miss me?", rgb=self._merc_chat_rgb())
            merc.speech_text = "All squared away. Miss me?"
            merc.speech_until = self.elapsed + 4.0
            self.inventory_ui.refresh_currency()
            self._refresh_quest_log_ui()
            self._sync_errand_button()
            self.persist()
        elif event == "back":
            merc.errand_fade = 1.0
            self._errand = None
            self.persist()
            self._sync_errand_button()

    # ------------------------------------------------------------------------------------------
    # Weekly mercenary wages (core/merc_wages.py)
    # ------------------------------------------------------------------------------------------
    def _mercenary_wage(self, merc) -> int:
        from assets.monsters.mercenary import MERC_START_LEVEL, MERCENARY_CATALOG

        spec = MERCENARY_CATALOG.get(merc.species_id)
        if spec is None:
            return 0
        return merc_wages.weekly_wage(spec["cost_copper"], merc.char_level - MERC_START_LEVEL)

    def _update_merc_wages(self) -> None:
        """Collect a due wage; an unpaid mercenary fades out and returns to Captain Vane."""
        merc = self.active_mercenary
        if self._errand is not None or merc is None or not merc.alive or merc.removed:
            return
        if not is_outdoors(self.current_zone):
            return
        left = self.profile.merc_wage_hours_left
        if left is not None and left > 0.0:
            return
        wage = self._mercenary_wage(merc)
        status, self.profile.merc_wage_hours_left = merc_wages.settle(left, wage, self.profile.currency)
        first = merc.name.split()[0]
        if status == "paid":
            note = f"Paid {first} a week's wages ({format_copper(wage)})."
            self.mmo.push_combat(note, rgb=(246, 206, 108))
            self.set_toast(note, 3.6)
            self.inventory_ui.refresh_currency()
            self.persist()
        elif status == "unpaid":
            self._depart_unpaid_mercenary(merc, wage)

    def _depart_unpaid_mercenary(self, merc, wage: int) -> None:
        if self.mercenary_inv_ui.visible:
            self.toggle_mercenary_inventory()
        line = merc_wages.DEPARTURE_LINES.get(merc.species_id, merc_wages.DEFAULT_DEPARTURE_LINE)
        merc.speech_text = line
        merc.speech_until = self.elapsed + 4.0
        self.mmo.push_dialogue(merc.name, self._mercenary_zone_label(), line, rgb=self._merc_chat_rgb())
        first = merc.name.split()[0]
        note = f"You couldn't pay {first}'s wages ({format_copper(wage)}). They return to Captain Vane."
        self.mmo.push_combat(note, rgb=(246, 118, 108))
        self.set_toast(note, 4.5)
        self._errand = MercErrand.depart(merc)
        self.persist()
        self._sync_errand_button()

    @staticmethod
    def _merc_chat_rgb() -> tuple[int, int, int]:
        from assets.monsters.mercenary import MERCENARY_CHAT_RGB

        return MERCENARY_CHAT_RGB

    def _hire_mercenary_contract(self, merc_id: str, *, free: bool = False) -> tuple[bool, str]:
        """Hire (or replace) a permanent mercenary via Captain Vane's recruitment ledger."""
        from ui.mercenary_ui import hire_mercenary

        if self._errand is not None:
            away = str(getattr(self._errand.merc, "name", "Your mercenary")).split()[0]
            return False, f"{away} is away on an errand. Wait for their return before hiring."

        ok, msg, new_merc, overflow = hire_mercenary(
            merc_id=merc_id,
            currency=self.profile.currency,
            player_inventory=self.profile.inventory,
            current_merc=self.active_mercenary,
            x=self.player.x - 1.4,
            y=self.player.y,
            z=self.player.z - 1.2,
            roster=self.profile.merc_roster,
            free=free,
        )
        if not ok or new_merc is None:
            return False, msg
        # Remove old mercenary from world lists if replaced
        old_merc = self.active_mercenary
        if old_merc is not None and old_merc in self.world_data.monsters:
            self.world_data.monsters.remove(old_merc)
        for ov_item in overflow:
            self.combat.spawn_ground_item(ov_item, self.player.x, self.player.y, self.player.z)
        self.active_mercenary = new_merc
        # The hire fee covers the first week.
        self.profile.merc_wage_hours_left = merc_wages.WAGE_PERIOD_HOURS
        self._sync_mercenary_to_active_zone()
        self.inventory_ui.refresh()
        self.inventory_ui.refresh_currency()
        self.persist()
        self.mmo.push_combat(msg, rgb=(142, 242, 168))
        self.set_toast(msg, 3.6)
        self._maybe_mercenary_remark("hired", chance=0.75, cooldown_s=6.0)
        return True, msg

    def _on_merc_inv_close_clicked(self) -> None:
        """Close button on the Mercenary Inventory: same effect as pressing [O] while it is open."""
        merc = self.active_mercenary
        if merc is None or not merc.alive or merc.removed:
            self.mercenary_inv_ui.hide()
        else:
            self.toggle_mercenary_inventory()

    def _build_tab_focus(self) -> TabFocus:
        """Register every tabbed window for [Tab]; the player's own windows come first, so they are the default."""
        focus = TabFocus()
        inv, cooking, merc = self.inventory_ui, self.cooking_ui, self.mercenary_inv_ui
        focus.register(
            "inventory",
            is_available=lambda: inv.has_tabs and not self.full_map.is_open,
            is_pointer_over=inv.is_pointer_over,
            cycle=inv.cycle_tab,
        )
        focus.register(
            "cooking",
            is_available=lambda: cooking.is_open,
            is_pointer_over=lambda: cooking.is_pointer_over() or inv.is_pointer_over(),
            cycle=cooking.toggle_mode,
        )
        focus.register(
            "mercenary",
            is_available=lambda: merc.visible and not self.full_map.is_open,
            is_pointer_over=merc.is_pointer_over,
            cycle=merc.cycle_tab,
        )
        focus.register(
            "map", is_available=lambda: self.full_map.has_sides, cycle=self.full_map.switch_side, exclusive=True)
        for name, ui in (("auction", self.auction_ui), ("chronicle", self.history_book_ui), ("catch_book", self.catch_book)):
            focus.register(name, is_available=lambda ui=ui: ui.is_open, cycle=ui.cycle_tab, exclusive=True)
        return focus

    def toggle_mercenary_inventory(self) -> None:
        """Toggle the standalone Mercenary Inventory (`[O]` key); the player's `[I]` inventory is independent.

        The merc panel (left) and player inventory (right) never overlap, so either may be open alone or
        together, in either order. Does NOTHING AT ALL when no living mercenary is currently hired.
        """
        merc = self.active_mercenary
        if merc is None or not merc.alive or merc.removed:
            return
        if self.mercenary_inv_ui.visible:
            if self.split_modal.is_open:
                self.split_modal.close()
            if self.discard_modal.is_open:
                self.discard_modal.close()
            if self.pending_split is not None and self.pending_split.source_inv is merc.inventory:
                self._cancel_pending_split()
            self.mercenary_inv_ui.hide()
        else:
            self.mercenary_inv_ui.show(merc)
            self._sync_errand_button()

    @property
    def is_profession_busy(self) -> bool:
        return self.fishing.is_active or self.mining.is_active

    def _build_hud(self) -> None:
        """Create the permanent HUD: health bars, toast banner, contextual hint pill and status readouts."""
        self.hud_root = Entity(parent=camera.ui)
        self._status_line: str = ""

        # Draggable Warcraft-style Red Player Health Bar (with Padlock toggle; buffs anchor above it!)
        self.health_bar_ui = PlayerHealthBarUI(parent=self.hud_root)
        # Independent Draggable Orange Mercenary Health Bar (shown only while a hired merc is alive!)
        self.merc_health_bar_ui = MercenaryHealthBarUI(parent=self.hud_root)
        self.spell_bar_ui = SpellBarUI(
            parent=self.hud_root,
            on_cast=lambda slot: self._use_action_slot(slot, clicked=True),
            on_changed=self.persist,
            is_covered=self._action_bar_covered,
        )
        self.summon_buff_bars_ui = SummonBuffBarsUI()

        # Center-top Toast / Active Fishing / Active Mining Banner
        self.banner_bg = _ui_layer(Entity(parent=self.hud_root, model="quad", position=(0, 0.39), scale=(1.08, 0.058), color=color.rgba32(28, 24, 42, 236), enabled=False), 32)
        self.banner_text = _ui_layer(Text(parent=self.hud_root, text="", origin=(0, 0), position=(0, 0.39), scale=0.92, color=color.rgb32(255, 224, 118), use_tags=False, enabled=False), 34)

        # Bottom-right contextual proximity hint pill (Fish / Mine Ore / Enter or Exit Tomb / Tomb Door)
        self.hint_bg = _ui_layer(Entity(parent=self.hud_root, model="quad", position=(0.64, -0.40), scale=(0.48, 0.048), color=color.rgba32(18, 36, 54, 232), enabled=False), 32)
        self.hint_text = _ui_layer(Text(parent=self.hud_root, text="", origin=(0, 0), position=(0.64, -0.40), scale=0.72, color=color.rgb32(148, 232, 255), use_tags=False, enabled=False), 34)

        self._hint_label: str = ""

        # Compact on-screen loading indicator pill (shown briefly while lazy scenes build; not a separate screen)
        self._loading_root = Entity(parent=camera.ui, enabled=False)
        self._loading_bg = _ui_layer(
            Entity(
                parent=self._loading_root,
                model="quad",
                position=(0.64, -0.455),
                scale=(0.44, 0.042),
                color=color.rgba32(22, 24, 38, 236),
            ),
            92,
        )
        self._loading_text = _ui_layer(
            Text(
                parent=self._loading_root,
                text="Loading...",
                origin=(0, 0),
                position=(0.64, -0.455),
                scale=0.72,
                color=color.rgb32(255, 226, 138),
                use_tags=False,
            ),
            94,
        )

        # Bottom-left live fog-of-war Tomb Block Mini-Map (shown only inside the Tomb!)
        self.tomb_minimap = TombBlockMiniMap(parent=self.hud_root)
        # Top-left WoW-style persistent local Overworld Mini-Map (cycled via [M])
        self.overworld_minimap = OverworldMiniMap(parent=self.hud_root)
        self.cinder_city_minimap = CinderCityMiniMap(parent=self.hud_root)
        self.indoor_clock = IndoorClockPill(parent=self.hud_root)
        # Corner panel shown in tombs / buildings; the full map opens over it without changing it
        self.tomb_map_mode: str = "minimap"  # "off" | "minimap" | "clock"
        self.indoor_map_mode: str = "clock"  # "off" | "clock"
        self.mercenary_inv_ui.on_close = self._on_merc_inv_close_clicked
        self.tomb_minimap.on_close = self._on_tomb_minimap_closed
        self.overworld_minimap.on_close = self._on_overworld_minimap_closed
        self.cinder_city_minimap.on_close = self._on_cinder_city_minimap_closed
        self.indoor_clock.on_close = self._on_indoor_clock_closed
        # Animated overhead white thought bubble for nearby Fishing / Mining interactables
        self.thought_bubble = ProfessionThoughtBubble(parent=self.hud_root)
        self._active_thought_kind: str | None = None

        # Help overlay box (built lazily on first [?] / [/])
        self.help_root = Entity(parent=camera.ui, enabled=False)
        self._help_built: bool = False

        # KO Pause overlay (built lazily on first player KO)
        self.ko_root = Entity(parent=camera.ui, enabled=False)
        self._ko_built: bool = False
        self.ko_detail_text: Text | None = None

        # [Esc] Exit Confirmation overlay (built lazily on first Esc exit prompt)
        self.exit_confirm_root = Entity(parent=camera.ui, enabled=False)
        self._exit_confirm_built: bool = False

    def _ensure_help_ui(self) -> None:
        if self._help_built:
            return
        self._help_built = True
        _ui_layer(Entity(parent=self.help_root, model="quad", position=(0, 0.0), scale=(1.18, 0.78), color=color.rgba32(14, 18, 30, 244)), 50)
        _ui_layer(Text(parent=self.help_root, text=HELP_TEXT, position=(-0.54, 0.34), scale=0.82, color=color.rgb32(230, 236, 246), use_tags=False), 52)

    def _ensure_ko_ui(self) -> Text:
        if not self._ko_built:
            self._ko_built = True
            _ui_layer(Entity(parent=self.ko_root, model="quad", position=(0.0, 0.16), scale=(0.82, 0.25), color=color.rgba32(146, 32, 38, 235)), 148)
            _ui_layer(Entity(parent=self.ko_root, model="quad", position=(0.0, 0.16), scale=(0.80, 0.23), color=color.rgba32(16, 14, 22, 246)), 149)
            _ui_layer(
                Text(
                    parent=self.ko_root,
                    text="KNOCKED OUT",
                    origin=(0, 0),
                    position=(0.0, 0.228),
                    scale=1.18,
                    color=color.rgb32(255, 102, 94),
                    use_tags=False,
                ),
                151,
            )
            self.ko_detail_text = _ui_layer(
                Text(
                    parent=self.ko_root,
                    text="",
                    origin=(0, 0),
                    position=(0.0, 0.158),
                    scale=0.78,
                    color=color.rgb32(242, 236, 230),
                    use_tags=False,
                ),
                151,
            )
            _ui_layer(
                Text(
                    parent=self.ko_root,
                    text="Review the Combat Log below · Press [Space] or [Enter] to Respawn",
                    origin=(0, 0),
                    position=(0.0, 0.095),
                    scale=0.68,
                    color=color.rgb32(255, 222, 134),
                    use_tags=False,
                ),
                151,
            )
        assert self.ko_detail_text is not None
        return self.ko_detail_text

    def _ensure_exit_confirm_ui(self) -> None:
        """Build the quit-confirmation dialog the first time it is needed."""
        if self._exit_confirm_built:
            return
        self._exit_confirm_built = True
        _ui_layer(
            Entity(
                parent=self.exit_confirm_root,
                model="quad",
                position=(0.0, 0.0, -0.30),
                scale=(2.4, 1.4),
                color=color.rgba32(6, 8, 14, 170),
            ),
            180,
        )
        _ui_layer(
            Entity(
                parent=self.exit_confirm_root,
                model="quad",
                position=(0.0, 0.02, -0.31),
                scale=(0.54, 0.27),
                color=color.rgba32(216, 174, 86, 248),
            ),
            181,
        )
        _ui_layer(
            Entity(
                parent=self.exit_confirm_root,
                model="quad",
                position=(0.0, 0.02, -0.32),
                scale=(0.52, 0.25),
                color=color.rgba32(16, 20, 30, 250),
            ),
            182,
        )
        _ui_layer(
            Text(
                parent=self.exit_confirm_root,
                text="EXIT GAME?",
                origin=(0, 0),
                position=(0.0, 0.095, -0.33),
                scale=0.95,
                color=color.rgb32(252, 218, 124),
                use_tags=False,
            ),
            185,
        )
        _ui_layer(
            Text(
                parent=self.exit_confirm_root,
                text="Your progress will be saved before exiting.",
                origin=(0, 0),
                position=(0.0, 0.040, -0.33),
                scale=0.64,
                color=color.rgb32(210, 220, 236),
                use_tags=False,
            ),
            185,
        )
        # Confirm Exit button ([Y] / Enter)
        _ui_layer(
            Entity(
                parent=self.exit_confirm_root,
                model="quad",
                collider="box",
                position=(-0.115, -0.042, -0.33),
                scale=(0.20, 0.062),
                color=color.rgba32(146, 44, 42, 245),
                on_click=self._confirm_exit_game,
            ),
            183,
        )
        _ui_layer(
            Text(
                parent=self.exit_confirm_root,
                text="[Y] Yes, Exit",
                origin=(0, 0),
                position=(-0.115, -0.042, -0.34),
                scale=0.72,
                color=color.rgb32(255, 238, 224),
                use_tags=False,
            ),
            186,
        )
        # Cancel button ([N] / Esc)
        _ui_layer(
            Entity(
                parent=self.exit_confirm_root,
                model="quad",
                collider="box",
                position=(0.115, -0.042, -0.33),
                scale=(0.20, 0.062),
                color=color.rgba32(42, 62, 92, 245),
                on_click=self._cancel_exit_confirm,
            ),
            183,
        )
        _ui_layer(
            Text(
                parent=self.exit_confirm_root,
                text="[N] Cancel",
                origin=(0, 0),
                position=(0.115, -0.042, -0.34),
                scale=0.72,
                color=color.rgb32(226, 236, 250),
                use_tags=False,
            ),
            186,
        )

    def open_exit_confirm(self) -> None:
        self._ensure_exit_confirm_ui()
        self.show_exit_confirm = True
        self.exit_confirm_root.enabled = True

    def _cancel_exit_confirm(self) -> None:
        self.show_exit_confirm = False
        self.exit_confirm_root.enabled = False

    def _confirm_exit_game(self) -> None:
        self.show_exit_confirm = False
        self.exit_confirm_root.enabled = False
        self.persist(flush=True)
        application.quit()

    def toggle_inventory(self) -> None:
        if self.catch_book.is_open or self.full_map.is_open or self.cooking_ui.is_open:
            return
        if self.show_help:
            self.show_help = False
            self.help_root.enabled = False
        self.inventory_ui.toggle()

    def _claim_sea_chart(self) -> None:
        state = self.profile.far_shore
        if far_shore.award_chart(state, self.profile.inventory):
            self.set_toast("Among the Abbot's robes: Orlan's Southern Chart!", 4.6)
        elif state.chart_owed:
            self.set_toast("The Abbot held Orlan's chart. Free a pack slot and see Orlan at Coral Cove.", 4.6)

    def _open_voyage(self, npc) -> bool:
        """Orlan's passage. False when `npc` is not Orlan, or has nothing to offer yet (they just talk)."""
        if npc.npc_id not in far_shore.ORLAN_IDS:
            return False
        if npc.npc_id == far_shore.FAR_ORLAN_ID:  # the way home is never locked
            self.story_note_ui.open(
                "The Voyage Home",
                "The boat is ready and the wind is fair for the north. Coral Cove, then?",
                action="sail",
                on_primary=lambda: self.sail("coral_cove"),
                secondary_label="Not Yet",
            )
            return True
        state = self.profile.far_shore
        if far_shore.deliver_chart(state, self.profile.inventory):
            self.persist()
        body = "The chart is pinned and the boat is provisioned. Three days south, past the reef. Say the word."
        if not state.unlocked:
            if not far_shore.hand_over_chart(state, self.profile.inventory):
                return False
            self.world_history.record("You returned Orlan's southern chart. The way south is open.", category="travel")
            self.persist()
            body = (
                "Orlan unrolls it and says nothing for a long while.\n\n\"That is my hand. Every rock of that reef. "
                "I will not land you anywhere gentle, understand. What walks that shore is not what walks this one.\""
            )
        self.story_note_ui.open(
            "The Southern Passage",
            body,
            action="sail",
            on_primary=lambda: self.sail("farshore"),
            secondary_label="War Plans",
            on_secondary=lambda: self._open_castle_court("invasion", only="THE INVASION FLEET", at_port=True),
        )
        return True

    def sail(self, destination: str) -> None:
        """Carry the party by ship to the `VOYAGE_SPOTS` entry `destination`."""
        if self.player_effects.is_stopped:
            self.set_toast("Frozen in time by Archmage's Stop!", 3.4)
            return
        self._close_all_windows()
        self.fishing.cancel()
        self.mining.cancel()
        self.combat.clear_projectiles(currency=self.profile.currency)
        self.combat_vis.clear_projectiles()
        spot = VOYAGE_SPOTS[destination]
        self.player.teleport(spot.x, spot.z, spot.facing_deg)
        self.world_history.record(f"You sailed to {spot.label}.", category="travel")
        if destination == "farshore":
            self._note_mail_deed("far_shore", spot.label, spot.biome_id)
            self._zoom_before_voyage = self.cam_rig.target_zoom
        else:
            self.cam_rig.target_zoom = self._zoom_before_voyage
        self.cam_rig.snap_to(self.player, yaw_deg=spot.cam_yaw_deg)
        if destination == "farshore":
            self._frame_landfall()
        self.world_scene.stream_around(spot.x, spot.z)
        self._stronghold_timer = 0.0
        self._update_strongholds(0.0)            # raise the Host's forts now, not in the first steps ashore
        self._sync_mercenary_to_active_zone()
        self._last_merc_biome = spot.biome_id
        self.set_toast(f"You make landfall at {spot.label}.", 4.0)
        self.persist()

    def _frame_landfall(self) -> None:
        """Drop and pull back the camera so the savannah, and what stands on it, is in view from the beach."""
        rig = self.cam_rig
        rig.pitch_deg = rig.target_pitch_deg = rig.PITCH_BOUNDS[0]
        rig.zoom = rig.target_zoom = 0.65

    def fast_travel_blocked_reason(self) -> str | None:
        """Return a lore reason if fast travel is forbidden from the player's current location."""
        if getattr(self, "player_effects", None) is not None and self.player_effects.is_stopped:
            return "Frozen in time by Archmage's Stop!"
        if self.current_zone == "overworld" and farshore.is_far(float(getattr(getattr(self, "player", None), "x", 0.0))):
            return "An ocean lies between you and home. Only Orlan's ship can carry you back."
        if self.current_zone == "bell_shrine" and (
            self.bell_shrine_data.level == "lower" or self.bell_shrine_data.is_riding_elevator
        ):
            return "Too deep beneath the swamp — the resonance of the Drowned Star blocks fast travel!"
        if self.current_zone == "tomb" and self.active_dungeon_theme == "desecrated_fane":
            return "Too deep beneath the swamp — the resonance of the Drowned Star blocks fast travel!"
        if self.current_zone == "tomb" and self.active_dungeon_theme == "crownwatch_catacombs":
            return "Too deep beneath the castle — the stone of the dead swallows every road home!"
        return None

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
        if "indoor_clock" in pos:
            icx, icy = pos["indoor_clock"]
            self.indoor_clock.root.x = icx
            self.indoor_clock.root.y = icy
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
        if "spell_bar" in pos and hasattr(self, "spell_bar_ui"):
            self.spell_bar_ui.place(*pos["spell_bar"])
        if "merc_health_bar" in pos and hasattr(self, "merc_health_bar_ui"):
            mhx, mhy = pos["merc_health_bar"]
            self.merc_health_bar_ui.root.x = mhx
            self.merc_health_bar_ui.root.y = mhy

    def _capture_hud_positions(self) -> bool:
        """Snapshot moved HUD pane positions into `profile.hud_positions`; returns True if any changed."""
        if not hasattr(self, "health_bar_ui"):
            return False
        current: dict[str, tuple[float, float]] = {
            "overworld_minimap": (round(float(self.overworld_minimap.root.x), 3), round(float(self.overworld_minimap.root.y), 3)),
            "tomb_minimap": (round(float(self.tomb_minimap.root.x), 3), round(float(self.tomb_minimap.root.y), 3)),
            "indoor_clock": (round(float(self.indoor_clock.root.x), 3), round(float(self.indoor_clock.root.y), 3)),
            "inventory": (round(float(self.inventory_ui.root.x), 3), round(float(self.inventory_ui.root.y), 3)),
            "health_bar": (round(float(self.health_bar_ui.root.x), 3), round(float(self.health_bar_ui.root.y), 3)),
            "merc_health_bar": (round(float(self.merc_health_bar_ui.root.x), 3), round(float(self.merc_health_bar_ui.root.y), 3)),
        }
        if hasattr(self, "spell_bar_ui"):
            current["spell_bar"] = (round(float(self.spell_bar_ui.root.x), 3), round(float(self.spell_bar_ui.root.y), 3))
        if self.mmo_vis._custom_pos_set:
            current["chat"] = (round(float(self.mmo_vis._compact_pos[0]), 3), round(float(self.mmo_vis._compact_pos[1]), 3))
        changed = False
        for k, xy in current.items():
            prev = self.profile.hud_positions.get(k)
            if prev is None:
                # Only persist non-zero/non-default positions unless already tracked
                mdef = MercenaryHealthBarUI.DEFAULT_POS
                bdef = SpellBarUI.DEFAULT_POS
                if (
                    k == "chat"
                    or (k == "health_bar" and (abs(xy[0]) > 0.002 or abs(xy[1] - (-0.452)) > 0.002))
                    or (k == "spell_bar" and (abs(xy[0] - bdef[0]) > 0.002 or abs(xy[1] - bdef[1]) > 0.002))
                    or (k == "merc_health_bar" and (abs(xy[0] - mdef[0]) > 0.002 or abs(xy[1] - mdef[1]) > 0.002))
                    or (k in ("overworld_minimap", "tomb_minimap", "indoor_clock", "inventory") and (abs(xy[0]) > 0.002 or abs(xy[1]) > 0.002))
                ):
                    self.profile.hud_positions[k] = xy
                    changed = True
            elif abs(prev[0] - xy[0]) > 0.002 or abs(prev[1] - xy[1]) > 0.002:
                self.profile.hud_positions[k] = xy
                changed = True
        return changed

    def persist(self, flush: bool = False) -> None:
        """Copy live state into the profile, then save it, writing at most once per `SAVE_MIN_INTERVAL_S`.

        The profile is always current on return. Inside the window only the disk write is deferred; `update`
        performs it when the window ends. Pass `flush=True` where the process may stop before then (quit,
        restart, update).
        """
        self._sync_profile()
        if not flush and time.monotonic() - self._last_save_at < SAVE_MIN_INTERVAL_S:
            self._save_pending = True
            return
        self._write_save()

    def _flush_pending_save(self) -> None:
        """Write a deferred save once the throttle window has passed."""
        if self._save_pending and time.monotonic() - self._last_save_at >= SAVE_MIN_INTERVAL_S:
            self._sync_profile()
            self._write_save()

    def _write_save(self) -> None:
        """Write the profile to disk now."""
        self._save_pending = False
        self._last_save_at = time.monotonic()
        save_profile(self.profile, self.save_path)

    def _sync_profile(self) -> None:
        """Gather state that lives outside the profile (mercenary, purses, kills, calendar) into it."""
        self._capture_hud_positions()
        errand = getattr(self, "_errand", None)
        if errand is not None and errand.departing:
            # Leaving over unpaid wages: keep level/gear/bag in the roster, no longer on contract.
            if errand.merc is not None and errand.merc.alive:
                merc_roster.store(self.profile.merc_roster, errand.merc)
            self.profile.mercenary_data = None
            self.profile.merc_errand = None
        elif errand is not None and errand.merc is not None and errand.merc.alive:
            self.profile.mercenary_data = errand.merc.to_save_dict()
            merc_roster.store(self.profile.merc_roster, errand.merc)
            self.profile.merc_errand = errand.to_dict()
        else:
            self.profile.merc_errand = None
            if self.active_mercenary is not None and self.active_mercenary.alive and not self.active_mercenary.removed:
                self.profile.mercenary_data = self.active_mercenary.to_save_dict()
                merc_roster.store(self.profile.merc_roster, self.active_mercenary)
            else:
                self.profile.mercenary_data = None
        self.profile.npc_purses.update(self.profile.emergence.market.bound_purses())
        world = getattr(self, "world_data", None)
        if world is not None:  # record kills made since the last 1 Hz sweep before writing the save
            self.profile.emergence.ecology.sync_kills(world.monsters)
        history = getattr(self, "world_history", None)
        if history is not None:
            history.calendar.sync_hour(self.time_of_day)
            self.profile.world_history = history.to_dict()

    def _open_auction_house(self) -> None:
        em = self.profile.emergence
        self.auction_ui.open(
            em.item_market.auction, em.item_market, self.profile.inventory, self.profile.currency,
            toast=lambda m: self.set_toast(m, 3.2), persist=self.persist,
        )

    def _open_auctioneer_menu(self, npc) -> None:
        ah = self.profile.emergence.item_market.auction

        def _talk() -> None:
            line = ah.remark(random) or npc.next_dialogue_line()
            npc.chat_text = line
            npc.chat_until = self.elapsed + 5.5
            self.mmo.push_dialogue(npc.name, "Crownwatch Auction House", line, rgb=(214, 226, 255))

        options = [
            NpcMenuOption("Talk", _talk, ROW_COLOR_TALK, TXT_COLOR_LIGHT),
            NpcMenuOption("Auctions", self._open_auction_house, ROW_COLOR_ACTION, TXT_COLOR_GOLD),
            NpcMenuOption(
                "Play Cards",
                lambda: self._start_card_match(npc.npc_id, npc.name, level=45),
                ROW_COLOR_ACTION,
                TXT_COLOR_GOLD,
            ),
        ]
        if ah.pending_claims():
            options.append(NpcMenuOption(f"Collect ({ah.pending_claims()})", self._open_auction_house, ROW_COLOR_ALT, TXT_COLOR_WARM))
        self.npc_menu_ui.open_menu(npc.name, options, target=npc)

    def _open_banker_menu(self, npc) -> None:
        """Banker Maud's menu: the tabs of the Ledger of Holdings that are managed at the Crownwatch Bank."""
        def _talk() -> None:
            line = self._npc_talk_line(npc)
            npc.chat_text = line
            npc.chat_until = self.elapsed + 5.5
            self.mmo.push_dialogue(npc.name, "Crownwatch Bank", line, rgb=(206, 238, 214))

        def _ledger(tab: str):
            return lambda: self._open_holdings_ledger(tab, ("bank", "guild", "sponsor"))

        options = [
            NpcMenuOption("Talk", _talk, ROW_COLOR_TALK, TXT_COLOR_LIGHT),
            NpcMenuOption("Deposits", _ledger("bank"), ROW_COLOR_ACTION, TXT_COLOR_GOLD),
            NpcMenuOption("Guild Stakes", _ledger("guild"), ROW_COLOR_ACTION, TXT_COLOR_GOLD),
            NpcMenuOption("Sponsorships", _ledger("sponsor"), ROW_COLOR_ACTION, TXT_COLOR_GOLD),
        ]
        pending = self.profile.emergence.holdings.total_pending()
        if pending:
            options.append(NpcMenuOption(f"Collect ({format_copper(pending)})", _ledger("bank"), ROW_COLOR_ALT, TXT_COLOR_WARM))
        self.npc_menu_ui.open_menu(npc.name, options, target=npc)

    def _gain_standing(self, faction_id: str, amount: int, reason: str) -> None:
        """Shift faction standing; a new tier is written to the Chronicle (never toasted)."""
        _, line = self.profile.emergence.factions.adjust(faction_id, amount, reason=reason)
        if line:
            self.world_history.record(line, category="world", importance=2)

    def _visit_exile(self, npc, *, delivered: bool) -> None:
        """Company and errands are how the shunned scholars of Gallowmere come to trust someone."""
        factions = self.profile.emergence.factions
        if delivered:
            self._gain_standing("exiled", 8, f"ran an errand for {npc.name}")
        if not factions.first_visit_today(npc.npc_id, int(self.world_history.calendar.total_hours // 24)):
            return
        gift = factions.exile_gift_count()
        self._gain_standing("exiled", 2, f"kept {npc.name} company")
        if gift:
            from assets.professions.herbalism import HERB_CATALOG

            herb = random.choice([h for h in HERB_CATALOG if h.biome == "fen" and h.rarity in ("common", "uncommon")])
            for _ in range(gift):
                self._stash_ingredient(herb.id)
            self.mmo.push_system(f"{npc.name} presses {gift}x {herb.name} into your hands.", rgb=(196, 178, 226))
        self.persist()

    def _open_miner_menu(self, npc) -> None:
        """The living dwarves outside the Echoing Caverns: talk, trade from their pack, or play cards."""
        trader = self._townsfolk_traders.setdefault(npc.npc_id, TownsfolkTrader(npc))
        self.npc_menu_ui.open_menu(npc.name, [
            NpcMenuOption("Talk", lambda: self._townsfolk_say(npc, self._npc_talk_line(npc)), ROW_COLOR_TALK, TXT_COLOR_LIGHT),
            NpcMenuOption("Trade", lambda: self._on_explorer_trade(trader), ROW_COLOR_ACTION, TXT_COLOR_GOLD),
            NpcMenuOption(
                "Play Cards",
                lambda: self._start_card_match(npc.npc_id, npc.name, level=12),
                ROW_COLOR_ACTION,
                TXT_COLOR_GOLD,
            ),
        ], target=npc)

    def _townsfolk_say(self, npc, line: str) -> None:
        npc.chat_text = line
        npc.chat_until = self.elapsed + 5.5
        self.mmo.push_dialogue(npc.name, "Dwarven Mountains", line, rgb=(246, 232, 198))

    def _trader_say(self, sp, line: str, duration: float = 4.0) -> None:
        """A line from the other side of a trade: an explorer's bubble, or a townsperson's dialogue."""
        if isinstance(sp, TownsfolkTrader):
            self._townsfolk_say(sp.npc, line)
        else:
            self.mmo.explorer_say(sp, line, px=self.player.x, pz=self.player.z, duration=duration)

    def _open_clanfolk_menu(self, npc) -> None:
        """Talk to one of the Hearthwind clans, or barter a realm fish, herb or stone they can't get out here."""
        from core.far_shore_life import barter_staple, staple_offer

        em = self.profile.emergence

        def _say(line: str) -> None:
            npc.chat_text = line
            npc.chat_until = self.elapsed + 5.5
            self.mmo.push_dialogue(npc.name, "Hearthwind Camp", line, rgb=(246, 232, 198))

        def _talk() -> None:
            if em.factions.first_visit_today(npc.npc_id, int(self.world_history.calendar.total_hours // 24)):
                self._gain_standing("hearthwind", 1, f"shared the fire with {npc.name}")
            _say(self._npc_talk_line(npc))

        def _barter() -> None:
            sold = barter_staple(self.profile.inventory, self.profile.currency, em.far_shore_sim)
            if sold is None:
                return
            item, pay = sold
            self._gain_standing("hearthwind", 1, "traded across the sea")
            self.inventory_ui.refresh()
            self.inventory_ui.refresh_currency()
            self.persist()
            _say(f"{item.name}, all the way from over the water! Here, {format_copper(pay)}.")

        offer = staple_offer(self.profile.inventory, em.far_shore_sim)
        if offer is None:
            _talk()
            return
        _idx, item, pay = offer
        self.npc_menu_ui.open_menu(npc.name, [
            NpcMenuOption("Talk", _talk, ROW_COLOR_TALK, TXT_COLOR_LIGHT),
            NpcMenuOption(f"Barter {item.name} ({format_copper(pay)})", _barter, ROW_COLOR_ACTION, TXT_COLOR_GOLD),
        ], target=npc)

    def _update_auction_events(self, dt: float) -> None:
        """Toast the player's own auction results (won / lost / sold); outbids and expiries stay quiet."""
        self._auction_event_timer += dt
        if self._auction_event_timer < 1.0:
            return
        self._auction_event_timer = 0.0
        ah = self.profile.emergence.item_market.auction
        if not ah.events:
            return
        from core.auction_house import TOASTED_EVENTS
        from core.currency import format_copper as _fc

        for ev in ah.pop_events():
            kind = ev.get("kind")
            if kind not in TOASTED_EVENTS:
                if kind == "outbid":
                    self.mmo.push_dialogue("Auction House", "Crownwatch", f"You were outbid on {ev['name']} by {ev['by']}.", rgb=(246, 214, 150))
                elif kind == "watching":
                    self.mmo.push_dialogue("Auction House", "Crownwatch", f"The {ev['name']} you are watching closes in {ev['hours']} hours.", rgb=(246, 214, 150))
                continue
            if kind == "won":
                self.set_toast(f"Auction won: {ev['name']} for {_fc(int(ev['price']))}. Collect it at the auction house.", 4.6)
            elif kind == "lost":
                self.set_toast(f"Auction lost: {ev['name']} sold to {ev['to']} for {_fc(int(ev['price']))}. Collect your refund at the auction house.", 4.6)
            else:
                self.set_toast(f"Auction sold: {ev['name']} for {_fc(int(ev['price']))} (you receive {_fc(int(ev.get('net', ev['price'])))}). Collect at the auction house.", 4.6)

    def _drain_blood_moon_notices(self) -> None:
        """Chronicle + chat lines queued by the Blood Moon clock (`core/blood_moon.py`); never a popup beyond dusk/dawn."""
        sim = self.profile.emergence.blood_moon
        for cat, line in sim.pop_chronicle():
            self.world_history.record(line, category=cat, importance=3)
        chat = sim.pop_chat()
        if not chat:
            return
        from core.blood_moon import DUSK_RGB

        for kind, handle, text in chat:
            if kind == "system":
                self.mmo.push_system(text, rgb=DUSK_RGB)
                self.set_toast(text, 4.2)
            else:
                self.mmo.push_dialogue(handle, "Overworld", text, rgb=(255, 176, 150))

    def _update_blood_moon(self, dt: float) -> None:
        """Overworld side of the Blood Moon: tidy the ephemeral undead, place newly rolled packs, run explorer fights."""
        from core import blood_moon as bm

        sim = self.profile.emergence.blood_moon
        monsters = self.world_data.monsters
        px, pz = self.player.x, self.player.z
        live = 0
        purge = False
        for m in monsters:
            if not bm.is_blood_moon_monster(m):
                continue
            if m.removed:
                purge = True
                continue
            far = math.hypot(m.x - px, m.z - pz) > bm.DESPAWN_RADIUS
            if far or (not sim.active and not m.engaged):  # left behind, or dawn broke
                m.removed = True
                purge = True
            elif m.alive:
                live += 1
        if purge:  # the visual layer evicts by id, so dropping the husks from the list is safe
            monsters[:] = [m for m in monsters if not (m.removed and bm.is_blood_moon_monster(m))]

        reqs, self._blood_requests = self._blood_requests, []
        if sim.active:
            for req in reqs[:2]:
                if live + len(req.species) > bm.MAX_LIVE:
                    continue
                n = self._spawn_blood_pack(req)
                if n:
                    live += n
                    sim.note_spawned(1)
        if live:
            self.mmo.update_skirmishes(monsters, dt, px, pz)

    def _troop_casualties(self, site_id: str, sess) -> list[str]:
        """Garrison troops lost in a live skirmish: anyone cut down, plus some of the wounded (a medic helps)."""
        import zlib

        hold = self.profile.emergence.frontier_outposts.holdings.get(site_id)
        medic = hold is not None and hold.count("medic") > 0
        chance = 0.15 if medic else 0.35
        chance *= self.profile.emergence.frontier_outposts.holdings.loss_mult(site_id)   # a Field Infirmary
        fallen: list[str] = []
        for c in sess.combatants:
            if not c.unit_id:
                continue
            if c.hp <= 0:
                fallen.append(c.unit_id)
            elif c.retreated or c.retreating:
                roll = (zlib.crc32(f"troop_wound|{site_id}|{sess.serial}|{c.handle}".encode("utf-8")) % 1000) / 1000.0
                if roll < chance:
                    fallen.append(c.unit_id)
        return fallen

    def _reward_fort_battle(self, site, ost, *, won: bool, player_helped: bool, razed: bool) -> None:
        """Standing and the toast after a contested fort is decided (3D skirmish or War Table), plus spoils when
        a stronghold was `razed` (a successful defence of a young bivouac must not pay the old bounty again)."""
        from core.frontier_outposts import RECLAIM_STANDING, war_spoils_bounty

        if not won:
            self.set_toast(f"Raiders carried the skirmish at {site.name}!", 4.2)
            return
        if not player_helped:
            return
        razed_t = ost.razed_from_tier if razed and ost.stage == "bivouac" else 0
        b_cop, b_xp, b_stand = war_spoils_bounty(razed_t) if razed_t >= 2 else (0, 0, 0)
        _, fac_line = self.profile.emergence.factions.adjust(
            "crownwatch", RECLAIM_STANDING + b_stand, reason=f"defended {site.name}"
        )
        if b_cop > 0:
            self.profile.currency.add(b_cop)
        if b_xp > 0:
            self._award_experience(b_xp, persist=False)
        if fac_line:
            self.world_history.record(fac_line, category="world", importance=1)
        self._note_mail_deed("fort_reclaim", site.name, site.primary_biome)
        if razed_t >= 2 and b_cop > 0:
            self.set_toast(
                f"Razed Tier {razed_t} stronghold at {site.name}! War Spoils: {format_copper(b_cop)} & +{b_xp} XP!", 4.8
            )
        else:
            self.set_toast(f"Victory at {site.name}! The frontier post is secured.", 4.2)

    def _teardown_skirmish_session(self, site_id: str, *, send_home: bool = False, patrol_after: bool = False) -> None:
        """Release explorers, clear live skirmish raiders (if aborted), and destroy projectile FX.
        When `patrol_after` is True, surviving garrison troops keep a brief close patrol around the fort."""
        sess = self._outpost_skirmishes.pop(site_id, None)
        if sess is None:
            return
        self.mmo.release_outpost_skirmish([c.handle for c in sess.combatants], send_home=send_home)
        if patrol_after and not send_home:
            alive_troops = [c.handle for c in sess.combatants if c.unit_id and c.hp > 0]
            if alive_troops:
                self.mmo.start_outpost_troop_patrol(
                    site_id, (sess.site.x, sess.site.z), duration_s=36.0, alive_handles=alive_troops,
                )
            else:
                self.mmo.release_outpost_troops(site_id)
        else:
            self.mmo.release_outpost_troops(site_id)
        if send_home:
            for r in sess.raiders:
                if getattr(r, "alive", False):
                    r.removed = True
        for p in sess.projectiles:
            ent = self._skirmish_proj_ents.pop(p.proj_id, None)
            if ent is not None:
                ent.enabled = False
                destroy(ent)

    def _sync_skirmish_projectile_visuals(self) -> None:
        """Sync lightweight unlit 3D bolt/spell-orb cubes for active live outpost skirmishes."""
        from ursina.shaders import unlit_shader

        active_projs: dict[int, Any] = {}
        for sess in self._outpost_skirmishes.values():
            for p in sess.projectiles:
                active_projs[p.proj_id] = p

        for pid in list(self._skirmish_proj_ents.keys()):
            if pid not in active_projs:
                ent = self._skirmish_proj_ents.pop(pid)
                ent.enabled = False
                destroy(ent)

        parent = self.world_scene.root
        for pid, p in active_projs.items():
            ent = self._skirmish_proj_ents.get(pid)
            if ent is None:
                ent = Entity(
                    parent=parent,
                    model="cube",
                    scale=(0.16, 0.16, 0.28),
                    color=color.rgb32(*p.rgb),
                    shader=unlit_shader,
                    unlit=True,
                )
                self._skirmish_proj_ents[pid] = ent
            ent.position = (p.x, p.y, p.z)
            ent.rotation_y = math.degrees(math.atan2(p.vx, p.vz))

    def _update_supply_wagons(self) -> None:
        """3D supply wagons near the player, and the raiders round one that was stopped (`core/supply_wagons.py`)."""
        import zlib

        from assets.monsters import spawn_monster
        from core import blood_moon as bm
        from core.frontier_outposts_site import OUTPOST_SPAWN_ID_PREFIX
        from core.supply_wagons import WAGON_UNITS_PER_HOUR, nearest_landmark
        from core.wagon_routes import wagon_xz

        fo = self.profile.emergence.frontier_outposts
        in_overworld = self.current_zone == "overworld"
        if not in_overworld or not fo.wagons.wagons:
            fo.wagons_held.clear()  # the fight is left behind: `_update_frontier_outposts` clears its raiders away
            if self._wagon_vis is not None:
                self._wagon_vis.clear()
            return
        px, pz = self.player.x, self.player.z
        monsters = self.world_data.monsters
        show = []
        for w in list(fo.wagons.wagons):
            x, z, facing = wagon_xz(self.world_data, w, fo.hour_fraction)
            show.append((w.serial, w.goods, x, z, facing, not w.ambushed))
            dist = math.hypot(x - px, z - pz)
            prefix = f"{OUTPOST_SPAWN_ID_PREFIX}wg~{w.serial}~"
            if w.serial in fo.wagons_held:
                if any(m.alive and not m.removed for m in monsters if m.id.startswith(prefix)):
                    if dist > 110.0:
                        fo.wagons_held.discard(w.serial)
                    continue
                line = fo.rescue_wagon(w.serial)
                if line:
                    self.world_history.record(line, category="world", importance=2)
                    self.set_toast(line, 4.0)
                    self.persist()
            elif w.ambushed and dist <= 65.0:
                site = nearest_landmark(x, z)
                band = bm.local_level_band(monsters, x, z)
                for idx in range(3):
                    species = site.raider_species[idx % len(site.raider_species)]
                    ang = math.tau * idx / 3.0 + 0.6
                    sx, sz = self.world_data.resolve_collisions(x + math.sin(ang) * 3.4, z + math.cos(ang) * 3.4, player_radius=0.65)
                    mid = f"{prefix}{idx}"
                    try:
                        rm = spawn_monster(
                            species, mid, sx, sz, y=float(self.world_data.sample_ground(sx, sz)[0]), temperament="aggressive",
                            facing_deg=math.degrees(math.atan2(px - sx, pz - sz)),
                            seed=zlib.crc32(mid.encode("utf-8")) & 0x7FFFFFFF, level=bm.pick_level(band, 0.35 + 0.15 * idx),
                        )
                    except (KeyError, ValueError):
                        continue
                    monsters.append(rm)
                    fo.wagons_held.add(w.serial)
        if self._wagon_vis is None:
            from world.supply_wagon_visuals import SupplyWagonVisuals

            self._wagon_vis = SupplyWagonVisuals(self.world_scene.root)
        rate = TIME_SPEEDS[self.time_speed_idx][0]
        self._wagon_vis.sync(show, (px, pz), self.world_data.sample_ground, self.elapsed, WAGON_UNITS_PER_HOUR * rate)

    def _update_frontier_outposts(self, dt: float) -> None:
        """Drive live unscripted Frontier Outpost skirmishes and static raider garrisons."""
        import zlib

        from assets.monsters import spawn_monster
        from core import blood_moon as bm
        from core.frontier_outposts import RECLAIM_STANDING
        from core.frontier_outposts_site import (
            OUTPOST_SITES,
            OUTPOST_SPAWN_ID_PREFIX,
            garrison_level_fractions,
            is_outpost_monster,
            raider_world_positions,
        )
        from core.fort_garrison import FULL_STRENGTH
        from core.frontier_skirmish import (
            CHARTERED_RAID_STAGING_SECONDS,
            FrontierSkirmishSession,
            skirmish_raider_positions,
            skirmish_staging_positions,
            skirmish_wave_plan,
            troop_perch_positions,
        )
        from world.overworld_data import sample_terrain_height

        fo = self.profile.emergence.frontier_outposts
        monsters = self.world_data.monsters
        px, pz = self.player.x, self.player.z
        player_far = farshore.is_far(px)
        in_overworld = self.current_zone == "overworld"
        region_sites = () if player_far else OUTPOST_SITES  # every fort stands on the near side

        # 1. Evict removed dead husks or obsolete occupation-epoch / stale skirmish raiders
        by_prefix: dict[str, list] = {}
        keep: list = []
        for m in monsters:
            if not is_outpost_monster(m):
                keep.append(m)
                continue
            parts = m.id.split("~")
            if len(parts) >= 5 and parts[1] == "hs":  # the garrison of a stronghold of the Host (`_update_strongholds`)
                if self._keep_stronghold_monster(m, parts[2], parts[3], int(parts[4])):
                    keep.append(m)
                continue
            if m.removed:
                continue
            if len(parts) >= 4 and parts[1] == "wg":  # raiders round a stopped supply wagon (`_update_supply_wagons`)
                if int(parts[2]) in fo.wagons_held:
                    keep.append(m)
                else:
                    m.removed = True
                continue
            if len(parts) >= 4 and parts[1] == "wh":  # the vanguard of a warhost (`_update_warhost`)
                march = fo.crown.march
                if march is not None and march.held and str(march.serial) == parts[2]:
                    keep.append(m)
                else:
                    m.removed = True
                continue
            if len(parts) >= 5 and parts[1] == "hf":  # a wave of the force a fleet put ashore (`_update_host_fleet`)
                fleet = fo.host.fleet
                if fleet is not None and fleet.held and [str(fleet.serial), str(fleet.waves_beaten)] == parts[2:4]:
                    keep.append(m)
                else:
                    m.removed = True
                continue
            if len(parts) >= 4 and parts[1] == "bh":  # the vanguard of an attack on the beachhead (`_update_beachhead`)
                attack = fo.host.invasion.attack
                if attack is not None and attack.held and str(attack.serial) == parts[2]:
                    keep.append(m)
                else:
                    m.removed = True
                continue
            if len(parts) >= 5 and parts[1] == "sk":
                sid, ser_str = parts[2], parts[3]
                sess = self._outpost_skirmishes.get(sid)
                if sess is None or str(sess.serial) != ser_str:
                    if m.alive:
                        m.removed = True
                    continue
                keep.append(m)
                continue
            if len(parts) < 4:
                continue
            sid, ser_str = parts[1], parts[2]
            ost = fo.states.get(sid)
            if ost is None or str(ost.occupation_serial) != ser_str or not fo.needs_raider_garrison(sid):
                if m.alive:
                    m.removed = True
                continue
            site = next((s for s in OUTPOST_SITES if s.site_id == sid), None)
            if site is not None and m.alive and not m.engaged and m.hp >= m.max_hp:
                if (site.x - px) ** 2 + (site.z - pz) ** 2 > 115.0 * 115.0:
                    m.removed = True
                    continue
            keep.append(m)
            by_prefix.setdefault(f"{sid}~{ser_str}", []).append(m)
        if len(keep) != len(monsters):
            monsters[:] = keep

        # 2. Live unscripted skirmishes (start within 85u, step frame-by-frame, abort beyond 115u)
        changed_visuals = False
        for site in region_sites:
            ost = fo.states[site.site_id]
            sk = ost.skirmish
            sess = self._outpost_skirmishes.get(site.site_id)
            d2 = (site.x - px) ** 2 + (site.z - pz) ** 2

            if sk is None:
                if sess is not None:
                    self._teardown_skirmish_session(site.site_id, send_home=False, patrol_after=False)
                continue

            if self._raid_site == site.site_id and self.war_table_ui.is_open:
                continue  # the player is at the War Table: the 3D fight waits, or is over for good once they command
            if sk.battle is not None:  # a commanded raid cut short by quitting: the captains finish it
                self._settle_raid(site.site_id)
                continue

            if not in_overworld or (sess is not None and d2 > 115.0 * 115.0):
                if sess is not None:
                    sk.live_active = False
                    self._teardown_skirmish_session(site.site_id, send_home=True)
                continue

            if sess is None:
                if d2 > 85.0 * 85.0:
                    continue
                staging = skirmish_staging_positions(site, len(sk.explorer_handles))
                explorers = self.mmo.attach_outpost_skirmish(sk.explorer_handles, staging)
                troops: list = []
                hold_for_sk = fo.holdings.get(site.site_id)
                if sk.kind == "raid_assault" and hold_for_sk is not None:
                    # The player's garrison musters in the courtyard, with ranged troops perched on the towers.
                    roster = fo.holdings.live_roster(site.site_id, tier=ost.tier)
                    troops = self.mmo.spawn_outpost_troops(
                        site.site_id,
                        roster,
                        troop_perch_positions(
                            site,
                            roster,
                            fort_tier=ost.tier,
                            tower_level=int(hold_for_sk.tower_level),
                            fort_works=tuple(hold_for_sk.works),
                        ),
                    )
                if not explorers and not troops:
                    continue
                from core.frontier_outposts_site import FRIENDLY_OUTPOST_STAGES
                fort_fac = "explorers" if ost.stage in FRIENDLY_OUTPOST_STAGES else "raiders"
                tower_lv = int(hold_for_sk.tower_level) if (hold_for_sk is not None and fort_fac == "explorers") else 0
                f_works = tuple(hold_for_sk.works) if (hold_for_sk is not None and fort_fac == "explorers") else ()
                tower_n = (
                    int(ost.tier >= 2 or tower_lv >= 1)
                    + int(ost.tier >= 3 or tower_lv >= 2)
                    + int("archer_tower" in f_works)
                    + int("ballista_bastion" in f_works)
                )
                band = bm.local_level_band(monsters, site.x, site.z)
                sk_band = fo.skirmish_band_for(site.site_id)
                base_species = sk_band.species if sk_band is not None else tuple(site.raider_species)
                waves = skirmish_wave_plan(
                    base_species,
                    fort_tier=ost.tier,
                    troop_count=len(troops),
                    tower_count=tower_n,
                    grand_siege=bool(sk.grand_siege),
                    strength=float(sk.strength),
                    kind=sk.kind,
                    serial=int(sk.serial),
                )
                wave0_species = waves[0]
                is_chartered_raid = fo.can_command(site.site_id)
                sk_positions = (
                    skirmish_raider_positions(site, count=len(wave0_species))
                    if sk.kind == "raid_assault"
                    else raider_world_positions(site, count=len(wave0_species))
                )
                sk_lvl_fracs = garrison_level_fractions(len(wave0_species), tier=ost.tier, sabotaged=ost.sabotaged)
                sk_raiders: list = []
                for idx, (species, (rx, rz)) in enumerate(zip(wave0_species, sk_positions)):
                    sx, sz = self.world_data.resolve_collisions(rx, rz, player_radius=0.65)
                    sy = float(sample_terrain_height(sx, sz))
                    mid = f"{OUTPOST_SPAWN_ID_PREFIX}sk~{site.site_id}~{sk.serial}~{idx}"
                    lvl = bm.pick_level(band, sk_lvl_fracs[idx])
                    try:
                        rm = spawn_monster(
                            species,
                            mid,
                            sx,
                            sz,
                            y=sy,
                            temperament="passive" if is_chartered_raid else "aggressive",
                            facing_deg=math.degrees(math.atan2(site.x - sx, site.z - sz)),
                            seed=zlib.crc32(mid.encode("utf-8")) & 0x7FFFFFFF,
                            level=lvl,
                        )
                    except (KeyError, ValueError):
                        continue
                    monsters.append(rm)
                    sk_raiders.append(rm)
                if not sk_raiders:
                    self.mmo.release_outpost_skirmish([sp.profile.handle for sp in explorers], send_home=True)
                    self.mmo.release_outpost_troops(site.site_id)
                    continue
                sk.live_active = True
                sess = FrontierSkirmishSession(
                    site,
                    sk.serial,
                    [*explorers, *troops],
                    sk_raiders,
                    fort_tier=ost.tier,
                    fort_faction=fort_fac,
                    sabotaged=ost.sabotaged,
                    tower_level=tower_lv,
                    fort_works=f_works,
                    staging_seconds=CHARTERED_RAID_STAGING_SECONDS if is_chartered_raid else 0.0,
                    pending_waves=waves[1:],
                )
                self._outpost_skirmishes[site.site_id] = sess
                if troops:  # regiments under strength ride out already hurt
                    hold = fo.holdings.get(site.site_id)
                    crew = [c for c in sess.combatants if c.unit_id]
                    for c, (unit_id, idx) in zip(crew, roster):
                        c.hp = max(1, int(c.max_hp * max(0.3, hold.strengths(unit_id)[idx] / FULL_STRENGTH)))
                        sess._sync_sp_hp(c)

            player_engaged = any(
                r.alive and r.engaged and math.hypot(r.x - px, r.z - pz) <= 10.0 for r in sess.raiders
            )
            outcome, sk_events = sess.step(
                dt,
                world_data=self.world_data,
                player_pos=(px, pz),
                player_engaged_raiders=player_engaged,
            )
            if sess.needs_next_wave():
                next_species = sess.pop_next_wave()
                if next_species:
                    band = bm.local_level_band(monsters, site.x, site.z)
                    w_pos = skirmish_raider_positions(site, count=len(next_species))
                    w_fracs = garrison_level_fractions(len(next_species), tier=ost.tier, sabotaged=ost.sabotaged)
                    w_num = sess.wave_index + 1
                    w_raiders: list = []
                    for idx, (species, (rx, rz)) in enumerate(zip(next_species, w_pos)):
                        sx, sz = self.world_data.resolve_collisions(rx, rz, player_radius=0.65)
                        sy = float(sample_terrain_height(sx, sz))
                        mid = f"{OUTPOST_SPAWN_ID_PREFIX}sk~{site.site_id}~{sk.serial}~w{w_num}_{idx}"
                        lvl = bm.pick_level(band, w_fracs[idx])
                        try:
                            rm = spawn_monster(
                                species,
                                mid,
                                sx,
                                sz,
                                y=sy,
                                temperament="aggressive",
                                facing_deg=math.degrees(math.atan2(site.x - sx, site.z - sz)),
                                seed=zlib.crc32(mid.encode("utf-8")) & 0x7FFFFFFF,
                                level=lvl,
                            )
                        except (KeyError, ValueError):
                            continue
                        monsters.append(rm)
                        w_raiders.append(rm)
                    if w_raiders:
                        sess.add_wave_raiders(w_raiders)
                        if sess.combatants:
                            lead = sess.combatants[0]
                            msg = f"More raiders on the road — wave {sess.wave_index + 1} of {sess.total_waves}!"
                            lead.sp.chat_text = msg
                            self.mmo.push_dialogue(lead.handle, site.name, msg, rgb=(255, 214, 148))
            for ev in sk_events:
                if ev.kind in ("callout", "retreat", "heal") and ev.text:
                    self.mmo.push_dialogue(ev.actor, site.name, ev.text, rgb=(255, 214, 148))

            if outcome is not None:
                explorers_won = outcome == "explorers_won"
                if explorers_won and fo.holdings.is_chartered(site.site_id):
                    fallen = self._troop_casualties(site.site_id, sess)
                    if fallen:
                        fo.holdings.apply_casualties(site.site_id, fallen, site.name)
                res = fo.resolve_live_skirmish(
                    site.site_id,
                    explorers_won=explorers_won,
                    player_helped=sess.player_helped,
                    guilds=self.profile.emergence.guilds,
                )
                self._teardown_skirmish_session(site.site_id, send_home=False, patrol_after=explorers_won)
                if res is not None:
                    line, imp = res
                    self.world_history.record(line, category="world", importance=imp)
                    self.profile.emergence.rumors.post(line, origin_biome=site.primary_biome)
                self._reward_fort_battle(site, ost, won=explorers_won, player_helped=sess.player_helped,
                                         razed=sk.kind == "explorer_push")
                changed_visuals = True

        self._sync_skirmish_projectile_visuals()

        if not in_overworld:
            if changed_visuals:
                self._sync_frontier_outposts()
                self.persist()
            return

        # 3. Quiet overrun/sacked sites (no active skirmish): spawn static garrison within 82u
        reclaimed_any = changed_visuals
        for site in region_sites:
            if not fo.needs_raider_garrison(site.site_id):
                continue
            ost = fo.states[site.site_id]
            epoch_key = f"{site.site_id}~{ost.occupation_serial}"
            garrison = by_prefix.get(epoch_key)
            if garrison is not None:
                if all(not m.alive for m in garrison):
                    line = fo.note_player_reclaimed(site.site_id)
                    if line:
                        from core.currency import format_copper
                        from core.frontier_outposts import war_spoils_bounty

                        razed_t = ost.razed_from_tier
                        b_cop, b_xp, b_stand = war_spoils_bounty(razed_t) if razed_t >= 2 else (0, 0, 0)
                        _, fac_line = self.profile.emergence.factions.adjust(
                            "crownwatch", RECLAIM_STANDING + b_stand, reason=f"reclaimed {site.name}"
                        )
                        if b_cop > 0:
                            self.profile.currency.add(b_cop)
                        if b_xp > 0:
                            self._award_experience(b_xp, persist=False)
                        self.world_history.record(line, category="world", importance=2)
                        if fac_line:
                            self.world_history.record(fac_line, category="world", importance=1)
                        self.profile.emergence.rumors.post(line, origin_biome=site.primary_biome)
                        if razed_t >= 2 and b_cop > 0:
                            self.set_toast(
                                f"Razed Tier {razed_t} stronghold at {site.name}! War Spoils: {format_copper(b_cop)} & +{b_xp} XP!",
                                4.8,
                            )
                        else:
                            self.set_toast(f"Reclaimed {site.name}! Surveyors are raising a frontier bivouac.", 4.2)
                        reclaimed_any = True
                continue

            if (site.x - px) ** 2 + (site.z - pz) ** 2 > 82.0 * 82.0:
                continue
            g_band = fo.garrison_band_for(site.site_id)
            g_species = g_band.species if g_band is not None else tuple(site.raider_species)
            r_positions = raider_world_positions(site, count=len(g_species))
            lvl_fracs = garrison_level_fractions(len(g_species), tier=ost.tier, sabotaged=ost.sabotaged)
            band = bm.local_level_band(monsters, site.x, site.z)
            for slot_i, (species, (rx, rz)) in enumerate(zip(g_species, r_positions)):
                mid = f"{OUTPOST_SPAWN_ID_PREFIX}{site.site_id}~{ost.occupation_serial}~{slot_i}"
                sx, sz = self.world_data.resolve_collisions(rx, rz, player_radius=0.65)
                sy = float(sample_terrain_height(sx, sz))
                lvl = bm.pick_level(band, lvl_fracs[slot_i])
                try:
                    rm = spawn_monster(
                        species,
                        mid,
                        sx,
                        sz,
                        y=sy,
                        temperament="aggressive",
                        facing_deg=math.degrees(math.atan2(px - sx, pz - sz)),
                        seed=zlib.crc32(mid.encode("utf-8")) & 0x7FFFFFFF,
                        level=lvl,
                    )
                except (KeyError, ValueError):
                    continue
                monsters.append(rm)

        if reclaimed_any:
            self._sync_frontier_outposts()
            self.persist()

    def _spawn_blood_pack(self, req) -> int:
        """Place one rolled pack on a ring around the player (or near a visible explorer). Returns monsters spawned."""
        import zlib

        from assets.monsters import spawn_monster
        from core import blood_moon as bm
        from world.overworld_data import CROWNWATCH_CENTER, sample_terrain_height, sample_water_level

        px, pz = self.player.x, self.player.z
        if farshore.is_far(px):
            return 0  # the Blood Moon is a mainland curse
        ax, az, dist = px, pz, req.dist
        if req.near_explorer:
            cands = [
                sp
                for sp in self.mmo.players
                if not (sp.in_tavern or sp.event_hold or sp.event_away)
                and 14.0 < math.hypot(sp.x - px, sp.z - pz) < 44.0
            ]
            if cands:
                sp = cands[min(len(cands) - 1, int(req.level_roll * len(cands)))]
                ax, az = sp.x, sp.z
                dist = 7.0 + 4.0 * (req.dist - bm.RING_MIN) / max(1e-6, bm.RING_MAX - bm.RING_MIN)
        rad = math.radians(req.angle_deg)
        bx, bz = ax + math.sin(rad) * dist, az + math.cos(rad) * dist
        if math.hypot(bx - CROWNWATCH_CENTER[0], bz - CROWNWATCH_CENTER[1]) < bm.SAFE_TOWN_RADIUS:
            return 0
        monsters = self.world_data.monsters
        spawned = 0
        for i, species in enumerate(req.species):
            x = bx + math.sin(rad + i * 2.1) * 1.9 * (1 if i else 0)
            z = bz + math.cos(rad + i * 2.1) * 1.9 * (1 if i else 0)
            x, z = self.world_data.resolve_collisions(x, z, player_radius=0.7)
            y = float(sample_terrain_height(x, z))
            if y < float(sample_water_level(x, z)) + 0.15:
                continue  # never rise out of a lake or the sea
            band = bm.local_level_band(monsters, x, z)
            level = bm.pick_level(band, (req.level_roll + 0.37 * i) % 1.0)
            try:
                m = spawn_monster(
                    species,
                    req.monster_id(i),
                    x,
                    z,
                    y=y,
                    temperament="aggressive",
                    facing_deg=math.degrees(math.atan2(px - x, pz - z)),
                    seed=zlib.crc32(req.monster_id(i).encode()) & 0x7FFFFFFF,
                    level=level,
                )
            except (KeyError, ValueError):
                continue
            monsters.append(m)
            spawned += 1
        return spawned

    def _update_world_event(self, dt: float) -> None:
        """Stage the weekly world event (`core/world_events.py`): stream the Ogre Warlord 3D boss, show/hide the
        explorer party rigs, and drive the real-time fight when the player is near the meet point.

        The sim is the source of truth; this only mirrors it. The per-frame cost is two attribute reads unless a
        live fight is running; everything else runs at ~1 Hz.
        """
        sim = self.profile.emergence.world_event_sim
        spec = sim.spec
        boss = self._world_boss
        in_overworld = self.current_zone == "overworld"
        if sim.live:  # scripted party damage, every frame
            near = (
                in_overworld
                and boss is not None
                and boss.alive
                and math.hypot(self.player.x - spec.meet[0], self.player.z - spec.meet[1]) < 110.0
            )
            if not near:
                sim.abort_live_fight()
            else:
                sim.state.player_damage = max(sim.state.player_damage, boss.player_damage)  # claims read this
                sim.boss_xy = (boss.x, boss.z)
                self.mmo.update_world_event_combat(
                    boss, dt, spec.meet, sim.present_handles(), sim.retreated_handles()
                )
                frac = sim.advance_live_fight(dt)
                if frac is not None:
                    boss.hp = min(boss.hp, max(1, int(math.ceil(frac * boss.max_hp))))
        self._world_event_timer += dt
        if self._world_event_timer < 1.0 and sim.revision == self._world_event_rev:
            return
        self._world_event_timer = 0.0

        from core.world_events import ANNOUNCE_RGB, JOIN_CHAT_RGB

        for kind, handle, text in sim.pop_chat():
            if kind == "system":
                self.mmo.push_system(text, rgb=ANNOUNCE_RGB)
                self.set_toast(text, 4.2)
            else:
                self.mmo.push_dialogue(handle, spec.zone_label, text, rgb=JOIN_CHAT_RGB)

        # --- the 3D boss mirrors the sim ---
        if boss is not None:
            sim.state.player_damage = max(sim.state.player_damage, boss.player_damage)
            sim.boss_xy = (boss.x, boss.z)
        if boss is not None and not boss.alive and sim.boss_alive:
            sim.note_boss_slain(by_player=True)  # felled by the player (alone, or beside a live party)
            self._world_boss = boss = None
        elif boss is not None and boss.removed:
            self._world_boss = boss = None
        if sim.boss_alive and boss is None:
            from assets.monsters import spawn_monster
            from world.overworld_data import sample_terrain_height

            bx, bz = spec.boss_pos
            face = math.degrees(math.atan2(spec.meet[0] - bx, spec.meet[1] - bz))
            boss = spawn_monster(
                spec.boss_species, spec.boss_id, bx, bz, y=float(sample_terrain_height(bx, bz)),
                facing_deg=face, seed=sim.state.serial,
            )
            if sim.state.boss_hp_frac < 1.0:
                boss.hp = max(1, int(math.ceil(sim.state.boss_hp_frac * boss.max_hp)))
            boss.player_damage = sim.state.player_damage  # contribution survives a reload
            self.world_data.monsters.append(boss)
            self._world_boss = boss
        elif not sim.boss_alive and boss is not None and boss.alive:
            if sim.state.boss_hp_frac <= 0.0:
                boss.hp = 0  # the party won: let the death animation play
            else:
                boss.removed = True  # withdrew unbeaten
            self._world_boss = None
        if boss is not None and boss.alive and self._world_boss is boss:
            sim.state.boss_hp_frac = max(0.01, boss.hp / max(1, boss.max_hp))

        self.profile.emergence.settle_world_events()  # careers & battlefield scars, before the save below

        # --- pay the player for any event that just ended (contribution-gated; see `compute_player_reward`) ---
        claim = sim.pop_player_claim()
        while claim is not None:
            self._pay_world_event_claim(claim)
            claim = sim.pop_player_claim()

        # --- engage live when the player is at the meet and the fight is staged ---
        if (
            sim.phase == "engaged"
            and not sim.live
            and in_overworld
            and boss is not None
            and boss.alive
            and math.hypot(self.player.x - spec.meet[0], self.player.z - spec.meet[1]) < 80.0
        ):
            sim.begin_live_fight()

        # --- the party rigs ---
        present: dict[str, tuple[float, float, float]] = {}
        if sim.live:
            stand = sim.party_stand_positions()
            present = {h: stand[h] for h in sim.present_handles() if h in stand}
        if sim.revision != self._world_event_rev:
            self._world_event_rev = sim.revision
            self.mmo.apply_event_party(sim.away_handles(), present)
            self.persist()

    def _pay_world_event_claim(self, claim) -> None:
        """Pay the player's contribution-gated world-event reward: on a win XP, copper and a hoard of Renowned
        (rarely Sacred) drops at the boss's feet. Off-screen results and token effort pay nothing."""
        import random as _random
        import zlib

        from assets.items import make_inventory_item
        from core.currency import format_copper
        from core.economy import scale_income
        from core.leveling import MONSTER_TAXONOMY, scaled_monster_xp
        from core.world_events import compute_player_reward, contribution_share
        from world.overworld_data import sample_terrain_height

        sim = self.profile.emergence.world_event_sim
        spec = sim.specs.get(claim.spec_id) or sim.spec
        if not claim.live:
            return
        share = contribution_share(spec, claim.player_damage)
        reward = compute_player_reward(spec, claim.serial, share, claim.win)
        if reward is None:
            return
        pct = int(round(share * 100))
        if not reward.win:
            self.mmo.push_system(
                f"You stood against the {spec.title} ({pct}% of its strength) before falling back.",
                rgb=(190, 210, 255),
            )
            self.world_history.record(f"You stood against the {spec.title} in the {spec.zone_label} and were turned back.", category="world")
            self.persist()
            return
        tax = MONSTER_TAXONOMY[spec.boss_species]
        xp = scaled_monster_xp(int(tax.base_xp * reward.xp_factor), tax.base_level, self.profile.level)
        self._award_experience(xp, persist=False)
        copper = scale_income(reward.copper_legacy)
        if copper > 0:
            self.profile.currency.add(copper)
            self.inventory_ui.refresh_currency()
        bx, bz = claim.boss_xy
        by = float(sample_terrain_height(bx, bz))
        rng = _random.Random(zlib.crc32(f"{spec.event_id}|{claim.serial}|drops".encode()))
        names: list[str] = []
        for item_id in reward.items:
            item = make_inventory_item(item_id, rng=rng)
            self.combat.spawn_ground_item(item, bx, by, bz, rng=rng)
            names.append(item.name)
        shown = ", ".join(names[:3]) + (f" and {len(names) - 3} more" if len(names) > 3 else "")
        self.mmo.push_system(
            f"{spec.title}'s hoard ({pct}% contribution): +{xp} XP, {format_copper(copper)}. "
            f"Treasures: {shown}.",
            rgb=(255, 224, 134),
        )
        self.set_toast(f"{spec.title} slain! {len(names)} treasures dropped at its feet.", 4.6)
        self.world_history.record(
            f"You helped fell the {spec.title} ({pct}% contribution) and claimed its hoard: {shown}.", category="world"
        )
        self._note_mail_deed("world_boss", spec.title, dominant_biome(bx, bz))
        self.persist()

    def _guild_ranks(self) -> dict[str, int]:
        """guild_id -> Moot rank (0 = leading), recomputed at most every 20 s (vendor price factors ask often)."""
        key = int(self.elapsed // 20.0)
        if key != self._guild_rank_cache[0]:
            ranks = {spec.guild_id: i for i, (spec, _st) in enumerate(self.profile.emergence.guilds.ranked_guilds())}
            self._guild_rank_cache = (key, ranks)
        return self._guild_rank_cache[1]

    def _sync_explorer_careers(self) -> None:
        """Put newly earned epithets and gear on the named explorers' rigs (cheap no-op until something changes)."""
        careers = self.profile.emergence.careers
        if careers.revision != self._career_rev:
            self._career_rev = careers.revision
            careers.sync_to_mmo(self.mmo)

    def _npc_talk_line(self, npc) -> str:
        """Townsfolk dialogue: Sybil forecasts, Orin astral remarks, market/ledger asides, or round-robin lines."""
        em = self.profile.emergence
        cinder_line = self.cinder_life.talk_line(npc.npc_id)
        if cinder_line:
            return cinder_line
        if npc.npc_id == "merchant_sybil" and em.astral is not None and random.random() < 0.72:
            return em.astral.sybil_forecast(
                market=em.market,
                item_market=em.item_market,
                weather_fronts=em.weather_fronts,
                living_dungeons=em.living_dungeons,
            )
        if npc.npc_id == "merchant_orin" and em.astral is not None and random.random() < 0.45:
            return em.astral.orin_aside()
        if em.market is not None and random.random() < 0.25:
            aside = em.market.npc_aside(npc.npc_id)
            if aside:
                return aside
        if em.item_market is not None and random.random() < 0.14:
            remark = em.item_market.remark(npc.npc_id)
            if remark:
                return remark
        from assets.npcs import vendors as _vendors

        prof = _vendors.vendor_for_npc(npc.npc_id)
        if prof is not None and random.random() < 0.30:
            gname = ""
            if prof.guild:
                for spec, _st in em.guilds.ranked_guilds():
                    if spec.guild_id == prof.guild:
                        gname = spec.name
                        break
            line = _vendors.vendor_remark(
                npc.npc_id, random, guild_name=gname, stop_label=getattr(self.world_data, "jester_stop_label", ""),
            )
            if line:
                return line
        return npc.next_dialogue_line()

    def _toggle_cemetery_gate(self) -> None:
        from world.cemetery_data import in_gate_sweep

        opening = not self.world_data.cemetery_gate_open
        if not opening and in_gate_sweep(self.player.x, self.player.z):
            self.set_toast("Step clear of the gate first.")
            return
        self.world_data.set_cemetery_gate(opening)
        self.set_toast("The iron gate groans open." if opening else "The iron gate clangs shut.")

    def _toggle_garden_gate(self) -> None:
        from world.garden_fence import in_gate_sweep

        opening = not self.world_data.garden_gate_open
        if not opening and in_gate_sweep(self.player.x, self.player.z):
            self.set_toast("Step clear of the gate first.")
            return
        self.world_data.set_garden_gate(opening)
        self.set_toast("The garden gate creaks open." if opening else "You latch the garden gate.")

    def _toggle_cinder_city_gate(self) -> None:
        opening = not self.cinder_city_data.south_gate_open
        if not opening and self.cinder_city_data.in_south_gate_sweep(self.player.x, self.player.z):
            self.set_toast("Step clear of the quarantine gate first.")
            return
        self.cinder_city_data.set_south_gate(opening)
        self.set_toast(
            "The quarantine gate groans open into Old Cinderstead."
            if opening
            else "The quarantine gate clangs shut."
        )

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

    def _set_hint_label(self, label: str) -> None:
        """Show `label` in the hint pill, sized to contain it: grows left from its right edge, then wraps and grows up."""
        if self._hint_label == label:
            return
        self._hint_label = label
        txt, bg = self.hint_text, self.hint_bg
        pad, max_w = 0.040, 0.62  # a wider pill would crowd the health and spell bars
        txt.text = wrap_to_width(txt, label, max_w - pad)
        bw = max(0.48, txt.width * txt.scale_x + pad)
        bh = max(0.048, txt.height * txt.scale_y + 0.024)
        bg.scale = (bw, bh)
        bg.x = txt.x = 0.88 - bw * 0.5
        bg.y = txt.y = -0.424 + bh * 0.5  # bottom edge stays put: the loading pill sits just below

    def enter_tomb(self, room_id: int = 0, entry_dir: str = "S", theme: str = "sun_tomb") -> None:
        """Transition cleanly from the overworld into a 25-room dungeon."""
        self.fishing.cancel()
        self.mining.cancel()
        self.current_zone = "tomb"
        self.active_dungeon_theme = theme
        self.combat.active_dungeon_theme = theme
        self.profile.emergence.living_dungeons.note_player_enter(theme)

        def _prepare_tomb() -> None:
            target_dungeon = self._get_dungeon(theme)
            self.tomb_dungeon = target_dungeon
            tomb_sc = self.zones.get_scene("tomb", create=True)
            if tomb_sc.dungeon is not target_dungeon:
                tomb_sc.dungeon = target_dungeon
            target_dungeon.room_history.clear()
            band = self.profile.emergence.living_dungeons.infestation_band(theme)
            if target_dungeon.apply_infestation(band):
                self.mmo.push_system(
                    f"{target_dungeon.display_name} is crawling. Expect more guardians than usual." if band == 2
                    else f"Something has been stirring in {target_dungeon.display_name}; there are a few extra guardians about.",
                    rgb=(226, 178, 132),
                )
            self.modals.close_zone_modals()
            self._cancel_spell_targeting()
            self.zones.set_only_active_scene("tomb")
            self._transition_tomb_room(room_id, entry_dir, announce_entry=True)

        dspec = DUNGEON_BY_ID.get(theme, DUNGEON_BY_ID["sun_tomb"])
        self.overworld_minimap.set_visible(False)
        self.mmo_vis.set_world_visible(False)
        self.mmo_vis.set_dungeon_layout(True)
        self.atmo.set_outdoor_enabled(dspec.outdoor_sky)
        self._run_with_loading_indicator("Loading Dungeon...", _prepare_tomb)

        lm_key = dspec.landmark_id
        if lm_key not in self.profile.discovered_landmarks:
            self.profile.discovered_landmarks.add(lm_key)
            self.persist()
        from assets.monsters.mercenary import merc_dialogue_key_for_tomb

        self._schedule_zone_remark(merc_dialogue_key_for_tomb(theme), chance=0.60)

    def _transition_tomb_room(self, room_id: int, entry_dir: str, announce_entry: bool = False) -> None:
        """Swap active tomb chamber geometry, teleport explorer to matching doorway, and update compass HUD."""
        self.mining.cancel()
        self.combat.clear_projectiles(currency=self.profile.currency)
        self.combat_vis.clear_projectiles()
        self.combat_vis.clear_popups()
        room_world = self.tomb_scene.load_room(room_id)
        self.combat.begin_room_entry_grace(0.95)
        spec = self.tomb_scene.active_spec

        self.player.world = room_world
        sx, sz, sf = spec.spawn_for_entry(entry_dir)
        self.player.teleport(sx, sz, sf)
        self.cam_rig.snap_to(self.player, yaw_deg=sf)
        self._sync_mercenary_to_active_zone()
        self._snap_pet_to_player()
        self._refresh_tomb_card()

        if announce_entry:
            self.set_toast(f"Entered {self.tomb_dungeon.display_name}", 3.4)

    def _refresh_tomb_card(self) -> None:
        self.tomb_minimap.refresh(self.tomb_dungeon, self.tomb_scene.current_room_id, facing_deg=self.player.facing_deg)

    def exit_tomb(self) -> None:
        """Return cleanly from the active dungeon back to its exterior entrance (or Sunken Undercroft for Desecrated Fane)."""
        self.mining.cancel()
        self.combat.active_dungeon_theme = None
        self.combat.clear_projectiles(currency=self.profile.currency)
        self.combat.room_entry_grace_timer = 0.0
        self.combat_vis.clear_projectiles()
        self.combat_vis.clear_popups()

        dspec = DUNGEON_BY_ID.get(self.active_dungeon_theme, DUNGEON_BY_ID["sun_tomb"])
        if self._tomb_scene is not None:
            self._tomb_scene.unload_room()
            self._tomb_scene.set_active(False)
        self.tomb_minimap.set_visible(False)

        return_spawns: dict[str, tuple[float, float, float]] = {
            "sun_tomb": TOMB_RETURN_SPAWN,
            "echoing_caverns": CAVERNS_RETURN_SPAWN,
            "the_ossuary": OSSUARY_RETURN_SPAWN,
            "shattered_keep": KEEP_RETURN_SPAWN,
            "smugglers_grotto": GROTTO_RETURN_SPAWN,
            "astral_realm": ASTRAL_RETURN_SPAWN,
            "forsaken_chapel": CHAPEL_RETURN_SPAWN,
            "valor": VALOR_RETURN_SPAWN,
            "desecrated_fane": BELL_SHRINE_FANE_RETURN_SPAWN,
            "crownwatch_catacombs": CATACOMBS_RETURN_SPAWN,
        }
        rx, rz, rf = return_spawns.get(dspec.dungeon_id, TOMB_RETURN_SPAWN)

        if dspec.return_zone != "overworld":
            ret_zone = dspec.return_zone
            ret_spec = self.zones.get(ret_zone)
            self.current_zone = ret_zone
            if ret_zone == "bell_shrine":
                self.bell_shrine_data.level = "lower"
                self.bell_shrine_data.elevator_state = "idle"
            load_lbl = (ret_spec.loading_label if ret_spec and ret_spec.loading_label else None) or "Loading..."
            self._run_with_loading_indicator(load_lbl, lambda: self.zones.set_only_active_scene(ret_zone))
            if ret_zone == "bell_shrine" and self.bell_shrine_scene is not None:
                self.bell_shrine_scene.sync_level_visibility()
            self.atmo.set_outdoor_enabled(False)
            self.mmo_vis.set_dungeon_layout(False)
            self.mmo_vis.set_world_visible(False)
            self.player.world = ret_spec.data if ret_spec is not None else self.world_data
            self.player.teleport(rx, rz, rf)
            self.cam_rig.snap_to(self.player, yaw_deg=rf)
            self._sync_mercenary_to_active_zone()
            self.set_toast(dspec.exit_toast or f"Returned to {dspec.exit_label}", 2.8)
            return

        self.current_zone = "overworld"
        self.zones.set_only_active_scene("overworld")
        self.atmo.set_outdoor_enabled(True)
        self.mmo_vis.set_dungeon_layout(False)
        self.mmo_vis.set_world_visible(True)
        self.mmo_vis.set_visible(self.show_hud and not self.show_help and not self.catch_book.is_open)

        self.player.world = self.world_data
        self.player.teleport(rx, rz, rf)
        self.cam_rig.snap_to(self.player, yaw_deg=front_facing_cam_yaw(rf))
        self._sync_mercenary_to_active_zone()
        self.set_toast(dspec.exit_toast or f"Emerged into {dspec.exit_label}", 2.6)

    def _apply_unwind_result(self, res) -> None:
        """Complete a Wizard's Unwind room rewind in the live Ursina tomb scene."""
        if res is None or self.current_zone != "tomb":
            return
        self.mining.cancel()
        self.combat.clear_projectiles(currency=self.profile.currency)
        self.combat_vis.clear_projectiles()
        self.combat_vis.clear_popups()
        room_world = self.tomb_scene.load_room(res.to_room_id)
        self.combat.begin_room_entry_grace(0.95)
        self.player.world = room_world
        sx, sz, sf = res.player_spawn
        self.player.teleport(sx, sz, sf)
        self.cam_rig.snap_to(self.player, yaw_deg=sf)
        self._sync_mercenary_to_active_zone()
        self._snap_pet_to_player()
        self._refresh_tomb_card()

    def _update_ko_sequence(self, dt: float) -> None:
        """Play the player's KO collapse, then reveal the respawn prompt once it has finished."""
        self.combat.tick_ko(dt)
        self.player.set_ko_pose(self.combat.ko_style, self.combat.ko_timer)
        if self.combat.ko_ready and not self.ko_root.enabled:
            self._ensure_ko_ui()
            self.ko_root.enabled = True

    def _ecology_respawn(self, ticket):
        """Rebuild a killed wild overworld monster once its seasonal spawn ticket is due (new id; same home)."""
        from assets.monsters import spawn_monster
        from world.overworld_data import sample_terrain_height

        try:
            return spawn_monster(
                species_id=ticket.species,
                monster_id=f"{ticket.mid}~{ticket.serial}",
                x=ticket.x,
                z=ticket.z,
                y=float(sample_terrain_height(ticket.x, ticket.z)),
                temperament=ticket.temperament,
                facing_deg=ticket.facing,
                seed=ticket.seed,
            )
        except (KeyError, ValueError):
            return None

    def _acknowledge_ko_respawn(self) -> None:
        """Respawn the player at full HP once they acknowledge the KO pause screen."""
        if not self.combat.ko_ready:
            return
        self.ko_root.enabled = False
        self.player.clear_ko_pose()
        self.player.trigger_respawn_halo()
        self.combat.respawn(self.active_monsters)
        self.combat_vis.clear_projectiles()
        self.player_effects.dispel_all()
        self.player_effects.active.clear()
        self._sync_character_stats()
        if self.current_zone == "tomb":
            self.tomb_dungeon.room_history.clear()
            self._transition_tomb_room(0, entry_dir="S")
        elif self.current_zone == "overworld" and farshore.is_far(self.player.x):
            spot = VOYAGE_SPOTS["farshore"]
            self.player.teleport(spot.x, spot.z, spot.facing_deg)
            self.cam_rig.snap_to(self.player, yaw_deg=spot.cam_yaw_deg)
            self._sync_mercenary_to_active_zone()
            self.set_toast("Orlan dragged you back to the beach. Mind the grass.", 3.4)
        else:
            if self.current_zone != "temple":
                self.enter_temple()
            rx, rz, rf = TEMPLE_RESPAWN_SPAWN
            self.player.teleport(rx, rz, rf)
            self.cam_rig.snap_to(self.player, yaw_deg=rf)
            self._sync_mercenary_to_active_zone()
            self.set_toast("Awakened inside Crownwatch Temple before Brother Aldric.", 3.4)

    def enter_interior(self, zone_id: str, spawn_override: tuple[float, float, float] | None = None) -> None:
        """Unified entry transition for any registered peaceful interior building.

        `spawn_override` (x, z, facing_deg) replaces the zone's door spawn (Wizard's Portal lands mid-temple).
        """
        spec = self.zones.get(zone_id)
        if spec is None or spec.entry_spawn is None:
            return
        self.fishing.cancel()
        self.mining.cancel()
        self.combat.clear_projectiles(currency=self.profile.currency)
        self.combat_vis.clear_projectiles()
        self.combat_vis.clear_popups()
        self.modals.close_zone_modals()
        self._cancel_spell_targeting()
        if spec is not None and not spec.is_safe_zone:
            self.combat.clear_projectiles(currency=self.profile.currency)
            self.combat_vis.clear_projectiles()
            self.combat_vis.clear_popups()
        self.cinder_city_minimap.set_visible(False)

        self.current_zone = zone_id
        load_lbl = spec.loading_label or "Loading..."
        if not self.zones.is_scene_loaded(zone_id):
            self._run_with_loading_indicator(
                load_lbl,
                lambda: self.zones.set_only_active_scene(zone_id),
            )
        else:
            self.zones.set_only_active_scene(zone_id)
        self.overworld_minimap.set_visible(False)
        self.tomb_minimap.set_visible(False)
        self.cinder_city_minimap.set_visible(False)
        self.indoor_map_mode = "clock"
        self.mmo_vis.set_world_visible(False)
        self.mmo_vis.set_dungeon_layout(False)
        self.atmo.set_outdoor_enabled(False)

        self.player.world = spec.data
        sx, sz, sf = spawn_override if spawn_override is not None else spec.entry_spawn
        self.player.teleport(sx, sz, sf)
        self.cam_rig.snap_to(self.player, yaw_deg=sf)
        self._sync_mercenary_to_active_zone()

        if spec.landmark_id and spec.landmark_id not in self.profile.discovered_landmarks:
            self.profile.discovered_landmarks.add(spec.landmark_id)
            self.persist()
        if spec.history_entry:
            self.world_history.record(spec.history_entry, category="travel")
        if spec.enter_toast:
            self.set_toast(spec.enter_toast, 3.6)
        if spec.on_enter is not None:
            spec.on_enter()
        merc = self.active_mercenary
        if (
            merc is not None
            and merc.species_id == "merc_rogue"
            and (zone_id in ("tavern", "temple", "library", "castle", "auction_hall") or zone_id in SITE_BY_ZONE)
            and random.random() < 0.25
        ):
            self._schedule_zone_remark("town_lay_low", chance=0.60)
        else:
            self._schedule_zone_remark(f"enter_{zone_id}", chance=0.60)

    def exit_interior(self, zone_id: str | None = None) -> None:
        """Unified exit transition returning from a peaceful interior back to the overworld."""
        zid = zone_id or self.current_zone
        spec = self.zones.get(zid)
        if spec is not None and spec.on_exit is not None:
            spec.on_exit()
        self.modals.close_zone_modals()
        self._cancel_spell_targeting()
        if spec is not None and not spec.is_safe_zone:
            self.combat.clear_projectiles(currency=self.profile.currency)
            self.combat_vis.clear_projectiles()
            self.combat_vis.clear_popups()
        self.cinder_city_minimap.set_visible(False)
        self.indoor_clock.set_visible(False)

        self.current_zone = "overworld"
        self.zones.set_only_active_scene("overworld")
        self.atmo.set_outdoor_enabled(True)
        self.mmo_vis.set_world_visible(True)
        self.mmo_vis.set_visible(self.show_hud and not self.show_help and not self.catch_book.is_open)

        self.player.world = self.world_data
        if spec is not None and spec.exit_pos_fn is not None:
            rx, rz, rf = spec.exit_pos_fn()
            self.player.teleport(rx, rz, rf)
            cam_yaw = front_facing_cam_yaw(rf) if spec.exit_cam_yaw is None else spec.exit_cam_yaw
            self.cam_rig.snap_to(self.player, yaw_deg=cam_yaw)
        self._sync_mercenary_to_active_zone()
        if spec is not None and spec.exit_toast:
            self.set_toast(spec.exit_toast, 2.4)

    def _on_enter_castle(self) -> None:
        self._castle_room_lbl = ""

    def _on_enter_cinder_city(self) -> None:
        self._cinder_city_district_lbl = ""
        self.combat.active_dungeon_theme = "cinder_city"  # its chests follow the living-dungeon sim like any tomb's
        # Outdoor cursed city: keep the sky dome enabled and start with the city minimap active
        self.atmo.set_outdoor_enabled(True)
        self.cinder_city_data.reveal_around(self.player.x, self.player.z)
        self.cinder_city_minimap.invalidate_texture()
        if self.cinder_city_map_mode == "full":
            self.cinder_city_map_mode = "minimap"

    def _on_exit_cinder_city(self) -> None:
        self.cinder_life.leave_city()
        self.combat.active_dungeon_theme = None
        self.cinder_city_minimap.set_visible(False)

    def _on_cinder_city_minimap_closed(self) -> None:
        if self.cinder_city_map_mode == "minimap":
            self.cinder_city_map_mode = "off"

    def _on_exit_tavern(self) -> None:
        if self.tavern_dice.is_active:
            self.stop_tavern_dice()
        if self._is_tavern_cards_active():
            self.stop_tavern_cards()
        if self.tavern_darts.is_active:
            self.stop_tavern_darts()
        if self.tavern_bar.is_active:
            self.stop_tavern_bar()

    def _on_enter_tavern(self) -> None:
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

    def enter_tavern(self) -> None:
        """Zone into the cozy two-story interior of The Pinecrest Inn."""
        self.enter_interior("tavern")

    def enter_library(self) -> None:
        self.enter_interior("library")

    def enter_temple(self) -> None:
        self.enter_interior("temple")

    def exit_temple(self) -> None:
        self.exit_interior("temple")

    def _on_merc_fallen(self, merc) -> None:
        """A hired merc died: keep level/gear/bag in the roster as *fallen* (Brother Aldric can revive them)."""
        if merc is not None and merc.species_id:
            merc_roster.store(self.profile.merc_roster, merc, fallen=True)
        self.active_mercenary = None
        self.profile.mercenary_data = None
        self.persist()

    def _open_revive_menu(self) -> None:
        """Brother Aldric's Revive submenu: one row per fallen merc with its level-scaled fee."""
        from assets.monsters.mercenary import MERCENARY_CATALOG

        cleric = self.temple_data.cleric
        entries = []
        for sid in merc_roster.fallen_ids(self.profile.merc_roster):
            spec = MERCENARY_CATALOG.get(sid)
            if spec is None:
                continue
            lv = merc_roster.entry_level(self.profile.merc_roster.get(sid))
            entries.append((sid, str(spec["name"]).split()[0], lv, merc_roster.revive_cost(lv)))
        if not entries:
            line = "None of your sellswords lie fallen. May it stay so."
            cleric.chat_text = line
            cleric.chat_until = self.elapsed + 5.5
            self.mmo.push_dialogue(cleric.name, "Crownwatch Temple", line, rgb=(214, 234, 255))
            return
        self.cleric_dialog_ui.open_revive(
            entries, on_pick=self._revive_merc, purse=self.profile.currency.total_copper, target=cleric
        )

    def _revive_merc(self, species_id: str) -> None:
        from assets.monsters.mercenary import MERCENARY_CATALOG

        cleric = self.temple_data.cleric
        if not merc_roster.is_fallen(self.profile.merc_roster, species_id):
            return
        name = str(MERCENARY_CATALOG[species_id]["name"]).split()[0]
        if self._errand is not None:
            line = "Your sellsword is away on an errand. Return when they are back, friend."
            cleric.chat_text = line
            cleric.chat_until = self.elapsed + 5.5
            self.mmo.push_dialogue(cleric.name, "Crownwatch Temple", line, rgb=(214, 234, 255))
            return
        cost = merc_roster.revive_cost(merc_roster.entry_level(self.profile.merc_roster.get(species_id)))
        if not self.profile.currency.can_afford(cost):
            line = f"Reviving {name} costs {format_copper(cost)}, and your purse is too light, friend."
        else:
            self.profile.currency.spend(cost)
            merc_roster.revive(self.profile.merc_roster, species_id)
            ok, _msg = self._hire_mercenary_contract(species_id, free=True)  # rejoins the party, no hire fee
            if ok:
                self.combat_vis.show_revive_halo(self.active_mercenary.id)
            self.inventory_ui.refresh_currency()
            self.persist()
            line = f"{name} walks again, and returns to your side with their gear. Light keep them."
            self.set_toast(f"{name} revived for {format_copper(cost)} and rejoined you!", 3.6)
            self.world_history.record(f"Brother Aldric revived {name} at Crownwatch Temple.", category="world")
        cleric.chat_text = line
        cleric.chat_until = self.elapsed + 5.5
        self.mmo.push_dialogue(cleric.name, "Crownwatch Temple", line, rgb=(214, 234, 255))

    def _cast_cleric_blessing(self) -> None:
        """Brother Aldric casts Apprentice's Bless (10 min) on the player."""
        spell = ApprenticeBless()
        cleric = self.temple_data.cleric
        if not spell.can_cast_on(cleric.faction, "player"):
            return
        self.player_effects.apply_spell(spell, caster_name=cleric.name)
        self._sync_character_stats()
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

    def _sync_equipped_gear(self) -> None:
        """Sync combat stats, 3D held weapon, and 3D armor visuals to the player's equipped inventory items."""
        eq_wpn = self.profile.inventory.get_equipped("weapon")
        if eq_wpn is None:
            self.combat.set_equipped_weapon(None)
            self.combat_vis.set_equipped_weapon(None)
        else:
            self.combat.set_equipped_weapon(weapon_from_inventory_item(eq_wpn))
            self.combat_vis.set_equipped_weapon(eq_wpn.item_id)
        eq_head = self.profile.inventory.get_equipped("armor", "head")
        eq_chest = self.profile.inventory.get_equipped("armor", "chest")
        eq_legs = self.profile.inventory.get_equipped("armor", "legs")
        eq_hands = self.profile.inventory.get_equipped("armor", "hands")
        eq_feet = self.profile.inventory.get_equipped("armor", "feet")
        eq_offhand = self.profile.inventory.get_equipped("offhand")
        if getattr(self, "player", None) is not None:
            self.player.set_equipped_armor(
                eq_chest, head_item=eq_head, legs_item=eq_legs, offhand_item=eq_offhand,
                hands_item=eq_hands, feet_item=eq_feet,
            )
            if self.player.wave_two_handed_sequence:
                is_still_single_2h = bool(
                    eq_wpn is not None
                    and getattr(self.combat.weapon, "two_handed", False)
                    and not getattr(self.combat.weapon, "dual_wield", False)
                )
                if not is_still_single_2h:
                    self.player.clear_emote(restore_weapon=bool(eq_wpn is not None))
            self._sync_player_weapon_grip()
        self._sync_character_stats()

    def _restore_weapon_after_bow(self) -> bool:
        """Redraw the weapon sheathed for a `/bow` and resync grip flags (shield reappears via player rig)."""
        self.combat.unsheath_weapon()
        self._sync_player_weapon_grip()
        return False

    def _update_player_guard(self, dt: float, *, typing_chat: bool = False, player_stopped: bool = False) -> None:
        """Raise the off-hand shield while right mouse is held (camera orbit still works); lower it otherwise."""
        from core.blocking import step_raise

        p = self.player
        if not held_keys["right mouse"]:
            self._rmb_on_bar = False
        can_guard = (
            (self.player_effects.morph_block_reduction > 0)
            if self.player_effects.is_morphed
            else p.has_shield
        )
        want = bool(
            can_guard
            and held_keys["right mouse"]
            and not self._rmb_on_bar  # that press aimed an action bar spell
            and not typing_chat
            and not player_stopped
            and not self.inventory_ui.is_open
            and not self.is_profession_busy
            and p.active_emote is None
            and p.sit_progress <= 1e-3
            and not self.combat.is_ko
        )
        p.guarding = want
        p.shield_raise = step_raise(p.shield_raise, want, dt)
        self.combat.shield_raised = p.shield_raise >= 0.6

    def _sync_player_weapon_grip(self) -> None:
        """Keep ExplorerController grip flags synchronized with drawn weapon handedness."""
        if getattr(self, "player", None) is None:
            return
        is_morphed = bool(getattr(self, "player_effects", None) is not None and self.player_effects.is_morphed)
        if hasattr(self.player, "set_morph_form"):
            self.player.set_morph_form(self.player_effects.morph_form if is_morphed else "")
        if is_morphed:
            dur = max(0.05, float(getattr(self.combat, "morph_swing_duration", 0.25)))
            self.player.morph_swing_t = (
                max(0.0, min(1.0, 1.0 - (self.combat.swing_timer / dur)))
                if self.combat.swing_timer > 0.0
                else 0.0
            )
            self.player.morph_swing_side = int(getattr(self.combat, "morph_swing_side", 1))
        else:
            self.player.morph_swing_t = 0.0
        is_wpn_active = bool(
            self.combat.is_weapon_visibly_drawn
            and not getattr(self, "is_profession_busy", False)
            and not is_morphed
        )
        is_dual = bool(is_wpn_active and getattr(self.combat.weapon, "dual_wield", False))
        is_two_h = bool(
            is_wpn_active
            and getattr(self.combat.weapon, "two_handed", False)
            and not is_dual
        )
        self.player.two_handed_grip = is_two_h
        self.player.dual_wield_grip = is_dual
        self.player.holding_one_handed_weapon = bool(is_wpn_active and not is_two_h and not is_dual)

    def _sync_mercenary_visual(self) -> None:
        """Immediately refresh the active hired mercenary's 3D equipped weapon & armor visual."""
        merc = getattr(self, "active_mercenary", None)
        if merc is None or not merc.alive or merc.removed:
            return
        m_vis = self.combat_vis._monster_visuals.get(merc.id)
        if m_vis is not None and getattr(m_vis, "monster", None) is merc and hasattr(m_vis, "_sync_equipped_gear"):
            m_vis._sync_equipped_gear()

    def _sync_character_stats(self) -> None:
        """Recompute live 4-stat character state (STR/DEX/MAG/VIT) from allocated points + equipped gear + active buffs/debuffs."""
        effects = getattr(self, "player_effects", None)
        self.player_stats = compute_character_stats(
            self.profile.inventory,
            effects,
            allocated_stats=self.profile.allocated_stats,
        )
        self.combat.apply_character_stats(self.player_stats)
        if getattr(self, "inventory_ui", None) is not None:
            self.inventory_ui.refresh_stats(self.player_stats, self.profile)
        req_state = self.profile.inventory.owner_level_and_stats()
        if req_state != getattr(self, "_last_req_state", None):
            self._last_req_state = req_state
            inv_ui = getattr(self, "inventory_ui", None)
            if inv_ui is not None and getattr(inv_ui, "is_open", False):
                inv_ui.refresh()
            shop_ui = getattr(self, "merchant_shop_ui", None)
            if shop_ui is not None and getattr(shop_ui, "is_open", False):
                shop_ui.refresh()

    def _award_experience(self, amount: int, *, persist: bool = True) -> LevelUpResult:
        """Grant experience points (including 0), log combat XP if >0, and announce level-ups in chat."""
        res = self.profile.add_xp(amount)
        if res.xp_gained > 0:
            self.mmo.push_combat(f"+{res.xp_gained} XP", rgb=(172, 224, 255))
        if res.levels_gained > 0:
            from assets.npcs.mmo_sim import ChatMessage

            pts = self.profile.unspent_stat_points
            pts_word = "point" if pts == 1 else "points"
            self.mmo.push_chat(
                ChatMessage(
                    sender="",
                    biome="Level Up",
                    text=(
                        f"You reached Level {res.new_level}! "
                        f"You have {pts} stat {pts_word} to spend in the Character tab."
                    ),
                    rgb=(255, 224, 118),
                    is_system=True,
                    channel="general",
                )
            )
            self.set_toast(f"Level Up! Reached Level {res.new_level} (+{res.levels_gained} stat pt)", 3.8)
        self._sync_character_stats()
        if persist and (res.xp_gained > 0 or res.levels_gained > 0):
            self.persist()
        return res

    def _note_room_cleared(self) -> None:
        """Tell the living-dungeon sim the first time the player kills off a tomb room's last hostile."""
        room_id = self.tomb_scene.current_room_id
        if room_id in self.tomb_dungeon.cleared_rooms:
            return
        if any(m.alive and not m.removed and not m.is_player_ally and m.species_id != "loot_chest"
               for m in self.active_monsters):
            return
        self.tomb_dungeon.cleared_rooms.add(room_id)
        self.profile.emergence.living_dungeons.note_player_room_clear(self.active_dungeon_theme)

    def _award_monster_kill_xp(self, ev) -> LevelUpResult:
        """Compute level-scaled XP for a defeated monster and award it (even if 0)."""
        amt = scaled_monster_xp(
            getattr(ev, "monster_xp_reward", 0),
            getattr(ev, "monster_level", 1),
            self.profile.level,
        )
        self._award_mercenary_kill_xp(ev)
        self._maybe_drop_familiar(ev)
        self._maybe_drop_monster_card(ev)
        return self._award_experience(amt)

    def _maybe_drop_monster_card(self, ev) -> None:
        """Roll for a Bestiary Card drop (and ultra-rare Holographic edition) from a defeated monster."""
        from core.card_catalog import CARD_CATALOG, roll_monster_card_drop

        sid = getattr(ev, "monster_species_id", None)
        if not sid:
            return
        res = roll_monster_card_drop(str(sid))
        if res is None:
            return
        card_sid, is_holo = res
        self.profile.card_collection.add_card(card_sid, holo=is_holo, qty=1)
        spec = CARD_CATALOG[card_sid]
        if is_holo:
            msg = f"ULTRA RARE! {ev.target_name} dropped a Holographic {spec.name} Card! Stored in your Card Binder."
            self.mmo.push_system(msg, rgb=(255, 224, 102))
            self.set_toast(msg, 6.0)
            history = getattr(self, "world_history", None)
            if history is not None:
                history.record(f"An explorer unearthed an ultra-rare Holographic {spec.name} Card!", category="economy", importance=2)
        else:
            msg = f"Card Found: {spec.name} Card (Power {spec.power}) stored in your Card Binder."
            self.mmo.push_system(msg, rgb=(232, 214, 168))
            self.set_toast(msg, 3.4)
        self.persist()

    def _start_card_match(
        self,
        opponent_id: str,
        opponent_name: str,
        *,
        level: int = 12,
        board_size: int = 3,
        wager_override: int | None = None,
    ) -> None:
        """Open a Bestiary Cards match against `opponent_name` using the player's Binder deck."""
        from core.card_game import BestiaryMatch, build_npc_deck

        hand_size = 8 if board_size >= 4 else 5
        player_hand = self.profile.card_collection.build_hand_for_match(hand_size=hand_size)
        opp_hand, diff, wager = build_npc_deck(
            opponent_id,
            level=level,
            hand_size=hand_size,
            seed=int(self.elapsed * 10) + self.profile.card_collection.wins,
        )
        if wager_override is not None:
            wager = max(0, int(wager_override))
        match = BestiaryMatch(
            player_hand,
            opp_hand,
            opponent_id=opponent_id,
            opponent_name=opponent_name,
            difficulty=diff,
            board_size=board_size,
            wager_copper=wager,
        )
        if self.current_zone == "tavern":
            self._start_tavern_cards_table(match)
            return
        if self.current_zone == "overworld":
            self._start_overworld_cards_table(match)
            return
        self.card_game_ui.open_match(match)

    def _ensure_cards_table_vis(self) -> TavernCardsVisuals:
        if self.tavern_cards_vis is None:
            from world.tavern_cards_visuals import TavernCardsVisuals

            tavern_root = self.tavern_scene.root if self.tavern_scene is not None else None
            self.tavern_cards_vis = TavernCardsVisuals(
                tavern_root,
                get_collection=lambda: self.profile.card_collection,
                get_currency=lambda: self.profile.currency,
                on_status=lambda msg: self.set_toast(msg, 3.0),
                on_persist=self.persist,
                on_result=self._on_card_match_result,
                on_rematch=lambda prev: self._start_card_match(
                    prev.opponent_id, prev.opponent_name, level=self.profile.level, board_size=prev.board_size
                ),
                on_close=self.stop_tavern_cards,
                on_first_card=self._on_card_match_begun,
            )
        return self.tavern_cards_vis

    def _is_tavern_cards_active(self) -> bool:
        return bool(self.tavern_cards_vis is not None and self.tavern_cards_vis.is_active)

    def _restore_overworld_cards_explorer(self) -> None:
        if self._overworld_cards_explorer is not None:
            sp, snap = self._overworld_cards_explorer
            self._overworld_cards_explorer = None
            for k, v in snap.items():
                setattr(sp, k, v)
            if isinstance(sp, TownsfolkNPC):
                self.world_scene._update_overworld_npc_visuals(self.player.x, self.player.z, force=True)
            w = self.mmo_vis._wanderer_by_id.get(id(sp)) if hasattr(self.mmo_vis, "_wanderer_by_id") else None
            if w is not None:
                w._set_weapons_visible(True)
        if self._overworld_cards_hidden_npcs:
            for nvis in self._overworld_cards_hidden_npcs:
                if getattr(nvis, "root", None) is not None:
                    nvis.root.enabled = True
            self._overworld_cards_hidden_npcs.clear()
        if self._cards_hid_combat_vis:
            self._cards_hid_combat_vis = False
            self.combat_vis.set_world_visible(True)

    def _start_tavern_cards_table(self, match) -> None:
        """Sit down at a Pinecrest Inn dining table for a 3D tabletop Bestiary Cards match."""
        vis = self._ensure_cards_table_vis()
        if self._tavern_cards_seated_npc:
            self.tavern_data.restore_npc_from_dice_table()
            self._tavern_cards_seated_npc = False
        self._restore_overworld_cards_explorer()

        # Find table & seat: reuse tournament opponent's table if already seated, else nearest dining table
        tables = self.tavern_data.tables
        opp_npc = next((n for n in self.tavern_data.npcs if n.name == match.opponent_name and n.floor == 1), None)
        if opp_npc is not None and opp_npc.role == "tournament":
            tx, tz, _hw, _hd = min(tables, key=lambda t: (t[0] - opp_npc.x) ** 2 + (t[1] - opp_npc.z) ** 2)
            # Sit opposite the tournament opponent
            player_side = -1 if opp_npc.z >= tz else 1
        else:
            tx, tz, _hw, hd = min(tables, key=lambda t: (t[0] - self.player.x) ** 2 + (t[1] - self.player.z) ** 2)
            player_side = -1
            if opp_npc is not None and opp_npc.role != "innkeeper":
                self.tavern_data.seat_npc_at_dice_table(opp_npc, seat_pos=(tx, 0.0, tz + hd + 0.38))
                self._tavern_cards_seated_npc = True

        board_parent = self.tavern_scene.root if self.tavern_scene is not None else None
        vis.start(
            match,
            table_x=tx,
            table_z=tz,
            player_side=player_side,
            board_parent=board_parent,
            makeshift_table=False,
        )
        if self.tavern_scene is not None:
            self.tavern_scene.set_card_table_active(True)
        self.player.set_visible(False)
        self.combat_vis.set_sword_visible(False)
        self.toast_until = 0.0
        self.banner_bg.enabled = False
        self.banner_text.enabled = False

    def _start_overworld_cards_table(self, match) -> None:
        """Set up a makeshift camp crate table outdoors for a 3D Bestiary Cards match with an explorer."""
        from ursina import scene as u_scene

        from core.card_table_spot import find_card_table_spot

        vis = self._ensure_cards_table_vis()
        self._restore_overworld_cards_explorer()

        sp = None
        if str(match.opponent_id).startswith("explorer:"):
            handle = str(match.opponent_id).split(":", 1)[1]
            sp = next(
                (p for p in self.mmo.players if getattr(getattr(p, "profile", None), "handle", None) == handle),
                None,
            )
        else:  # a townsperson out here (the dwarven miners) sits down at the table too
            sp = next((n for n in self.world_data.overworld_npcs if n.npc_id == match.opponent_id), None)

        if sp is not None:
            dist = math.hypot(sp.x - self.player.x, sp.z - self.player.z)
            if 0.2 < dist <= 6.0:
                tx = (self.player.x + sp.x) * 0.5
                tz = (self.player.z + sp.z) * 0.5
            else:
                yaw_r = math.radians(getattr(self.player, "facing_deg", 0.0))
                tx = self.player.x + math.sin(yaw_r) * 1.15
                tz = self.player.z + math.cos(yaw_r) * 1.15
            player_side = -1 if sp.z >= tz else 1
        else:
            tx = self.player.x
            tz = self.player.z + 1.15
            player_side = -1

        spot = find_card_table_spot(self.active_world, self.player.x, self.player.z, tx, tz)
        if spot is None:  # hemmed in by walls, water or cliffs: play in the flat card window instead
            self.stop_tavern_cards()
            self.card_game_ui.open_match(match)
            return
        tx, tz = spot
        gy, _water = self.active_world.sample_ground(tx, tz)
        table_y = gy + 0.52

        if sp is not None:
            opp_z = tz - player_side * 1.22
            gy_opp, _ = self.active_world.sample_ground(tx, opp_z)
            seat = {"x": tx, "y": gy_opp, "z": opp_z, "facing_deg": 180.0 if player_side == -1 else 0.0}
            if isinstance(sp, TownsfolkNPC):
                seat["seated"] = True
            else:
                seat |= {
                    "ground_y": gy_opp,
                    "interact_held": True,
                    "active_emote": "sit",
                    "emote_timer": 0.0,
                    "emote_duration": 9999.0,
                    "sit_progress": 1.0,
                }
                sp.grounded = True
                sp.speed_ratio = 0.0
            self._overworld_cards_explorer = (sp, {k: getattr(sp, k) for k in seat})
            for k, v in seat.items():
                setattr(sp, k, v)
            if isinstance(sp, TownsfolkNPC):  # rebuild their rig at the table now
                self.world_scene._update_overworld_npc_visuals(self.player.x, self.player.z, force=True)

        vis.start(
            match,
            table_x=tx,
            table_y=table_y,
            table_z=tz,
            player_side=player_side,
            board_parent=u_scene,
            makeshift_table=True,
        )
        # Clear the area around the camp table: hide mercenary, summons, monsters, and player rig
        if getattr(self.combat_vis.world_root, "enabled", True):
            self.combat_vis.set_world_visible(False)
            self._cards_hid_combat_vis = True
        self.player.set_visible(False)
        self.combat_vis.set_sword_visible(False)
        self.toast_until = 0.0
        self.banner_bg.enabled = False
        self.banner_text.enabled = False

    def stop_tavern_cards(self) -> None:
        """Stand up from the 3D card table (Pinecrest Inn or overworld camp) and restore exploration."""
        if not self._is_tavern_cards_active():
            return
        if self.tavern_cards_vis is not None:
            self.tavern_cards_vis.stop()
        self.profile.emergence.card_tournament.player_seated = False
        if self.tavern_scene is not None:
            self.tavern_scene.set_card_table_active(False)
        if self._tavern_cards_seated_npc:
            self.tavern_data.restore_npc_from_dice_table()
            self._tavern_cards_seated_npc = False
        self._restore_overworld_cards_explorer()
        self.player.set_visible(True)
        self.cam_rig.snap_to(self.player, yaw_deg=self.cam_rig.yaw_deg, frame_room=False)

    def _start_tournament_match(self) -> None:
        """Launch the player's scheduled 1v1 match in The Pinecrest Card Cup."""
        tourney = self.profile.emergence.card_tournament
        opp = tourney.player_current_opponent()
        if not opp:
            self.set_toast(tourney.status_summary(self.world_history.calendar), 3.4)
            return
        round_levels = (16, 26, 38)
        lvl = round_levels[min(tourney.current_round, len(round_levels) - 1)]
        self._start_card_match(f"tourney:{opp}", opp, level=lvl, board_size=3, wager_override=0)
        tourney.player_seated = True

    def _on_card_match_begun(self, match) -> None:
        """First card down: save a cup match as under way, so closing the game concedes it."""
        if match.opponent_id.startswith("tourney:"):
            self.profile.emergence.card_tournament.player_match_started = True
            self.persist(flush=True)

    def _show_tournament_status(self) -> None:
        """Print current Pinecrest Card Cup status and bracket to chat and toast."""
        tourney = self.profile.emergence.card_tournament
        summary = tourney.status_summary(self.world_history.calendar)
        self.set_toast(summary, 4.2)
        self.mmo.push_system(summary, rgb=(244, 214, 128))
        if tourney.rounds:
            for line in tourney.bracket_lines():
                self.mmo.push_system(line, rgb=(226, 214, 178))

    def _tournament_menu_options(self) -> list:
        """Context-menu actions on Bramwell for The Pinecrest Card Cup."""
        from core.card_tournament import ENTRY_FEE_COPPER, WITHDRAW_REFUND_COPPER

        tourney = self.profile.emergence.card_tournament
        opts: list[NpcMenuOption] = []
        if tourney.phase == "registering":
            if not tourney.player_registered:
                def _reg() -> None:
                    ok, msg = tourney.register_player(self.profile.currency, self.world_history.calendar)
                    self.set_toast(msg, 3.8)
                    self.mmo.push_system(msg, rgb=(166, 244, 184) if ok else (244, 176, 148))
                    if ok:
                        self.persist()

                opts.append(
                    NpcMenuOption(
                        f"Register: Card Cup ({ENTRY_FEE_COPPER}c)",
                        _reg,
                        ROW_COLOR_ACTION,
                        TXT_COLOR_GOLD,
                    )
                )
            else:
                def _withdraw() -> None:
                    ok, msg = tourney.withdraw_player(self.profile.currency)
                    self.set_toast(msg, 3.6)
                    self.mmo.push_system(msg, rgb=(244, 214, 148))
                    if ok:
                        self.persist()

                opts.append(
                    NpcMenuOption(
                        f"Withdraw: Card Cup (+{WITHDRAW_REFUND_COPPER}c)",
                        _withdraw,
                        ROW_COLOR_ALT,
                        TXT_COLOR_WARM,
                    )
                )
        elif tourney.phase == "active":
            opp = tourney.player_current_opponent()
            if opp:
                opts.append(
                    NpcMenuOption(
                        f"Play Cup Match (vs. {opp})",
                        self._start_tournament_match,
                        ROW_COLOR_ACTION,
                        TXT_COLOR_GOLD,
                    )
                )
        opts.append(
            NpcMenuOption(
                "Card Cup Bracket" if tourney.rounds else "Card Cup Schedule",
                self._show_tournament_status,
                ROW_COLOR_ALT,
                TXT_COLOR_LIGHT,
            )
        )
        return opts

    def _on_explorer_play_cards(self, sp) -> None:
        handle = str(getattr(getattr(sp, "profile", None), "handle", "Explorer"))
        self._start_card_match(f"explorer:{handle}", handle, level=explorer_level(sp, default=10))

    def _maybe_drop_familiar(self, ev) -> None:
        """Very rarely a slain foe leaves a drop-only familiar charm: into the pack, or at its feet if full."""
        item_id = roll_familiar_drop(getattr(ev, "monster_species_id", None), getattr(ev, "monster_xp_reward", 0))
        if item_id is None:
            return
        from assets.items import make_inventory_item, parse_item_rarity

        item = make_inventory_item(item_id)
        if self.profile.inventory.add_item(item) is None:
            gy, _water = self._pet_ground(ev.x, ev.z, ev.y)
            self.combat.spawn_ground_item(item, ev.x, gy, ev.z)
            where = "Your pack is full: it lies where the foe fell."
        else:
            where = "It is in your pack."
        msg = f"A stroke of luck! {ev.target_name} dropped an {item.name}. {where}"
        self.mmo.push_system(msg, rgb=parse_item_rarity(item.rarity).color_rgb)
        self.set_toast(msg, 6.0)
        self.persist()

    def _award_mercenary_kill_xp(self, ev) -> None:
        """Give the hired mercenary its own level-scaled share of a kill; it spends its own stat points."""
        merc = getattr(self, "active_mercenary", None)
        if merc is None or not merc.alive or merc.removed:
            return
        amt = scaled_monster_xp(
            getattr(ev, "monster_xp_reward", 0),
            getattr(ev, "monster_level", 1),
            merc.char_level,
        )
        res = merc.award_xp(amt)
        if res.levels_gained > 0:
            from assets.npcs.mmo_sim import ChatMessage

            self.mmo.push_chat(
                ChatMessage(
                    sender="",
                    biome="Level Up",
                    text=f"{merc.name} reached Level {res.new_level}!",
                    rgb=(255, 224, 118),
                    is_system=True,
                    channel="general",
                )
            )
            merc_ui = getattr(self, "mercenary_inv_ui", None)
            if merc_ui is not None and getattr(merc_ui, "is_open", False):
                merc_ui.refresh()
            self.persist()

    def _on_spend_stat_point(self, stat_key: str) -> None:
        """Spend 1 accumulated level-up point on a permanent core attribute increase."""
        if not self.profile.spend_stat_point(stat_key):
            return
        self._sync_character_stats()
        self.persist()

    def _begin_spell_targeting(self, pending: PendingSpellTarget) -> None:
        """Enter beneficial spell target-selection mode and switch to the targeting reticle cursor."""
        self._pending_spell_target = pending
        self.game_cursor.set_mode("target")

    def _cancel_spell_targeting(self, toast: str | None = None) -> None:
        """Exit beneficial spell target-selection mode and restore the default gauntlet cursor."""
        self._pending_spell_target = None
        self.game_cursor.set_mode("target" if self._is_staff_charge_targeting_active() else "default")
        if toast:
            self.set_toast(toast, 2.2)

    @staticmethod
    def _is_staff_charge_modifier_held() -> bool:
        """Return True while Ctrl is held to aim (Shift is reserved for sprint) an equipped staff/wand spell charge."""
        return bool(
            held_keys["control"]
            or held_keys["left control"]
            or held_keys["right control"]
        )

    def _is_staff_charge_targeting_active(self) -> bool:
        """Return True when holding Ctrl with a charged staff, wand or mace ready to target-cast."""
        if self._pending_spell_target is not None:
            return False
        if not self._is_staff_charge_modifier_held():
            return False
        if (
            self.combat.is_ko
            or self.show_help
            or self.show_exit_confirm
            or self.mmo_vis.is_chat_input_active
            or self.modals.blocks_movement()
            or self.inventory_ui.is_open
            or self.mercenary_inv_ui.visible
            or self.merchant_shop_ui.is_open
            or self.cooking_ui.is_open
            or self.is_profession_busy
            or self.catch_book.is_open
            or self.full_map.is_open
            or self.tavern_dice.is_active
            or self._is_tavern_cards_active()
            or self.tavern_darts.is_active
            or self.tavern_bar.is_active
        ):
            return False
        if not self.combat.has_weapon_equipped:
            return False
        from assets.weapons.base import InventoryMaceWeapon, InventoryStaffWeapon

        wpn = self.combat.weapon
        return isinstance(wpn, (InventoryStaffWeapon, InventoryMaceWeapon)) and wpn.can_cast_spell

    def _sync_staff_charge_cursor(self) -> None:
        """Keep the targeting reticle active while Ctrl is held with a charged staff, wand or mace."""
        if self._pending_spell_target is not None:
            return
        self.game_cursor.set_mode("target" if self._is_staff_charge_targeting_active() else "default")

    def _pick_staff_spell_target(self) -> object | None:
        """Return `"player"`, a `Monster`/ally/chest, a `TavernDoor`, or None under the pointer."""
        # 1. HUD unit bars
        if self.health_bar_ui.is_pointer_over():
            return "player"
        if (
            self.merc_health_bar_ui.is_pointer_over()
            and self.active_mercenary is not None
            and self.active_mercenary.alive
            and not self.active_mercenary.removed
        ):
            return self.active_mercenary
        summon_hit = self.summon_buff_bars_ui.summon_at_pointer()
        if summon_hit is not None:
            return summon_hit

        # 2. Do not click through non-unit-bar UI panels into the 3D world
        if (
            self.inventory_ui.is_pointer_over()
            or self.mercenary_inv_ui.is_pointer_over()
            or self.mmo_vis.is_pointer_over_chat()
            or self.overworld_minimap.is_pointer_over()
            or self.tomb_minimap.is_pointer_over()
            or self.indoor_clock.is_pointer_over()
            or self.buff_bar_ui.is_pointer_over()
            or self.spell_bar_ui.is_pointer_over()
        ):
            return None

        # 3. Project 3D world candidates (player, all living monsters/allies/chests, and closed doors)
        aspect = float(getattr(window, "aspect_ratio", 16.0 / 9.0) or (16.0 / 9.0))
        projected: list[tuple[object, float, float, float, float, float]] = []

        self._project_world_actor(projected, aspect, "player", self.player.x, self.player.y, self.player.z, 1.85, 0.52)

        for m in self.active_monsters:
            if not m.alive or m.removed:
                continue
            m_h = max(1.1, float(getattr(m, "height", getattr(m, "body_height", 1.75)) or 1.75))
            m_r = max(0.45, float(getattr(m, "radius", m.collision_radius) or 0.55))
            self._project_world_actor(projected, aspect, m, m.x, m.y, m.z, m_h, m_r)

        if self.current_zone == "tavern" and self.tavern_data is not None:
            for door in getattr(self.tavern_data, "doors", ()):
                if getattr(door, "is_open", False):
                    continue
                dy = float(getattr(door, "y", self.player.y))
                self._project_world_actor(projected, aspect, door, float(door.x), dy, float(door.z), 2.1, 0.65)

        return pick_screen_target(projected, float(mouse.x), float(mouse.y))

    def _pick_ground_spell_target(self) -> object | None:
        """Raycast the mouse cursor onto the ground for ground-targeted spells (e.g. Totems)."""
        if (
            self.health_bar_ui.is_pointer_over()
            or self.merc_health_bar_ui.is_pointer_over()
            or self.summon_buff_bars_ui.summon_at_pointer() is not None
            or self.inventory_ui.is_pointer_over()
            or self.mercenary_inv_ui.is_pointer_over()
            or self.mmo_vis.is_pointer_over_chat()
            or self.overworld_minimap.is_pointer_over()
            or self.tomb_minimap.is_pointer_over()
            or self.indoor_clock.is_pointer_over()
            or self.buff_bar_ui.is_pointer_over()
            or self.spell_bar_ui.is_pointer_over()
        ):
            return None
        from panda3d.core import Point2, Point3
        from core.spell_targeting import GroundTarget

        aspect = float(getattr(window, "aspect_ratio", 16.0 / 9.0) or (16.0 / 9.0))
        ndc = Point2(float(mouse.x) * 2.0 / aspect, float(mouse.y) * 2.0)
        near_cam, far_cam = Point3(), Point3()
        if not camera.lens.extrude(ndc, near_cam, far_cam):
            return None
        p0 = scene.get_relative_point(camera, near_cam)
        p1 = scene.get_relative_point(camera, far_cam)
        dy = float(p1.y - p0.y)
        if abs(dy) < 1e-5:
            return None
        plane_y = float(self.player.y)
        gx, gy, gz = float(self.player.x), plane_y, float(self.player.z)
        for _ in range(3):
            t = (plane_y - float(p0.y)) / dy
            if t <= 0.0:
                return None
            gx = float(p0.x) + float(p1.x - p0.x) * t
            gz = float(p0.z) + float(p1.z - p0.z) * t
            if self.active_world is not None:
                gy = float(self.active_world.sample_ground(gx, gz)[0])
                plane_y = gy
            else:
                gy = plane_y
                break
        return GroundTarget(gx, gy, gz)

    @staticmethod
    def _project_world_actor(
        projected: list[tuple[object, float, float, float, float, float]],
        aspect: float,
        obj: object,
        wx: float,
        wy: float,
        wz: float,
        height: float,
        radius: float,
    ) -> None:
        from panda3d.core import Point2, Point3

        p_bot_cam = camera.get_relative_point(scene, Point3(wx, wy, wz))
        p_top_cam = camera.get_relative_point(scene, Point3(wx, wy + height, wz))
        depth = 0.5 * (float(p_bot_cam.z) + float(p_top_cam.z))
        if depth <= 0.25 or float(p_bot_cam.z) <= 0.15 or float(p_top_cam.z) <= 0.15:
            return
        p2_bot = Point2()
        p2_top = Point2()
        if not camera.lens.project(p_bot_cam, p2_bot) or not camera.lens.project(p_top_cam, p2_top):
            return
        cx = 0.5 * (float(p2_bot.x) + float(p2_top.x)) * 0.5 * aspect
        bot_y = float(p2_bot.y) * 0.5
        top_y = float(p2_top.y) * 0.5
        screen_h = abs(top_y - bot_y)
        half_w = max(0.036, screen_h * max(0.36, radius / max(0.8, height)))
        projected.append((obj, cx, bot_y, top_y, half_w, depth))

    def _pick_beneficial_spell_target(self, spell) -> object | None:
        """Return `"player"`, a `Monster`/ally, or None under the current mouse pointer."""
        # 1. HUD unit bars (works in both 1st-person and 3rd-person, and while Inventory is open)
        if self.health_bar_ui.is_pointer_over():
            return "player"
        if (
            self.merc_health_bar_ui.is_pointer_over()
            and self.active_mercenary is not None
            and self.active_mercenary.alive
            and not self.active_mercenary.removed
        ):
            return self.active_mercenary
        summon_hit = self.summon_buff_bars_ui.summon_at_pointer()
        if summon_hit is not None:
            return summon_hit

        # 2. Do not click through open UI panels into the 3D world
        if (
            self.inventory_ui.is_pointer_over()
            or self.mercenary_inv_ui.is_pointer_over()
            or self.mmo_vis.is_pointer_over_chat()
            or self.overworld_minimap.is_pointer_over()
            or self.tomb_minimap.is_pointer_over()
            or self.indoor_clock.is_pointer_over()
            or self.buff_bar_ui.is_pointer_over()
            or self.spell_bar_ui.is_pointer_over()
        ):
            return None

        # 3. Project 3D world candidates (player + active zone monsters/allies) into camera.ui space
        aspect = float(getattr(window, "aspect_ratio", 16.0 / 9.0) or (16.0 / 9.0))
        projected: list[tuple[object, float, float, float, float, float]] = []

        # Include player body (visible in 3rd-person)
        self._project_world_actor(projected, aspect, "player", self.player.x, self.player.y, self.player.z, 1.85, 0.52)

        # Include living allies (and for 'any' wards, other spell-targetable monsters)
        tgt_type = str(getattr(spell, "target_type", "self_or_allies") or "self_or_allies").lower()
        for m in self.active_monsters:
            if not m.alive or m.removed:
                continue
            if tgt_type != "any" and not m.is_player_ally:
                continue
            m_h = max(1.1, float(getattr(m, "height", getattr(m, "body_height", 1.75)) or 1.75))
            m_r = max(0.45, float(getattr(m, "radius", 0.55) or 0.55))
            self._project_world_actor(projected, aspect, m, m.x, m.y, m.z, m_h, m_r)

        return pick_screen_target(projected, float(mouse.x), float(mouse.y))

    def _resolve_spell_target_click(self) -> None:
        """Resolve a Left-Click while in spell-targeting mode; always resets cursor to default."""
        pending = self._pending_spell_target
        self._cancel_spell_targeting()
        if pending is None:
            return
        if pending.source_kind == "action_bar":
            self._cast_learned(pending.spell_id, aimed=True)
            return
        if self.player_effects.is_stopped:
            self.set_toast("Frozen in time by Archmage's Stop!", 2.2)
            return
        if self.player_effects.cannot_cast_spells:
            msg = (
                "Cannot cast spells while morphed! Right-click your Morph icon to revert."
                if self.player_effects.is_morphed
                else "Silenced! You cannot cast spells."
            )
            self.set_toast(msg, 2.2)
            return
        from assets.magic import SPELL_CATALOG

        spell = SPELL_CATALOG.get(pending.spell_id)
        if spell is None:
            return
        target = self._pick_beneficial_spell_target(spell)
        if target is None:
            self.set_toast(f"No valid target selected — cancelled {pending.spell_name}.", 2.2)
            return
        self._execute_beneficial_spell_on_target(pending, spell, target)

    def _execute_beneficial_spell_on_target(self, pending: PendingSpellTarget, spell, target) -> None:
        """Validate target, consume 1 charge from the source item, and apply beneficial spell."""
        ok, err = is_valid_beneficial_target(
            spell,
            target,
            player_pos=(self.player.x, self.player.y, self.player.z),
            max_range=pending.cast_range,
        )
        if not ok:
            self.set_toast(err, 2.4)
            return

        item = self.profile.inventory.get_slot(pending.slot_idx) if pending.slot_idx is not None else None
        if item is None or str(getattr(item, "spell_id", "") or "") != pending.spell_id:
            return
        if item.charges <= 0:
            self.set_toast(
                f"{item.name} is out of charges — let it refresh or visit Cantor Orin at the Faire.",
                3.0,
            )
            return
        if not item.consume_charge():
            return
        rem, max_c = item.charges, item.max_charges
        src_name = item.name

        eff_type = str(getattr(spell, "effect_type", "buff") or "buff").lower()
        if target == "player":
            if eff_type == "healing":
                heal_amt = (
                    spell.roll_healing()
                    if hasattr(spell, "roll_healing")
                    else max(1, int(getattr(spell, "healing_max", 6)))
                )
                before = self.combat.hp
                self.combat.hp = min(self.combat.max_hp, self.combat.hp + heal_amt)
                gained = self.combat.hp - before
                self.player_effects.apply_spell(spell, caster_name=src_name)
                self.player_aura_vis.update(
                    self.player_effects,
                    self.player.x,
                    self.player.y,
                    self.player.z,
                    self.elapsed,
                    visible=(not self.catch_book.is_open and not self.full_map.is_open),
                )
                msg = f"Cast {spell.name} on yourself (+{gained} HP, {rem}/{max_c} left)!"
                rgb = (130, 236, 174)
            elif eff_type == "dispel":
                washed = self.player_effects.cleanse()
                self._sync_character_stats()
                washed_s = ", ".join(washed) if washed else "nothing to wash away"
                msg = f"Cast {spell.name} on yourself ({washed_s}; {rem}/{max_c} left)!"
                rgb = (255, 244, 190)
            else:
                self.player_effects.apply_spell(spell, caster_name=src_name)
                self._sync_character_stats()
                self.player_aura_vis.update(
                    self.player_effects,
                    self.player.x,
                    self.player.y,
                    self.player.z,
                    self.elapsed,
                    visible=(not self.catch_book.is_open and not self.full_map.is_open),
                )
                msg = f"Cast {spell.name} on yourself ({rem}/{max_c} left)!"
                rgb = (152, 226, 255)
        else:
            ev_kind, detail = apply_beneficial_spell_to_monster(spell, target)
            detail_s = f" ({detail}, {rem}/{max_c} left)" if detail else f" ({rem}/{max_c} left)"
            msg = f"Cast {spell.name} on {target.name}{detail_s}!"
            rgb = (130, 236, 174) if ev_kind == "heal" else (152, 226, 255)

        self.inventory_ui.refresh()
        self.persist()
        self.mmo.push_combat(msg, rgb=rgb)

    def _on_inventory_use_charge(self, slot_idx: int) -> None:
        """Invoke 1 spell charge on a right-clicked charged item (non-weapon armor/trinket, or beneficial-spell staff)."""
        if self.player_effects.is_stopped:
            self.set_toast("Frozen in time by Archmage's Stop!", 2.2)
            return
        if self.player_effects.cannot_cast_spells:
            msg = (
                "Cannot cast spells while morphed! Right-click your Morph icon to revert."
                if self.player_effects.is_morphed
                else "Silenced! You cannot cast spells."
            )
            self.set_toast(msg, 2.2)
            return
        from assets.magic import SPELL_CATALOG

        item = self.profile.inventory.get_slot(slot_idx)
        if item is None:
            return
        sp_id = str(getattr(item, "spell_id", "") or "")
        if not sp_id or getattr(item, "max_charges", 0) <= 0:
            return
        spell = SPELL_CATALOG.get(sp_id)
        if spell is None:
            self.set_toast(f"Unknown spell on {item.name}.", 2.4)
            return
        is_weapon = (getattr(item, "category", "") or "").strip().lower() == "weapon"
        eff_type = str(getattr(spell, "effect_type", "damage") or "damage").lower()
        if is_weapon and eff_type not in ("healing", "buff", "regen", "summon", "unwind", "portal"):
            return
        if item.charges <= 0:
            self.set_toast(f"{item.name} is out of charges — let it refresh or visit Cantor Orin at the Faire.", 3.0)
            return
        if spell_requires_target_selection(spell):
            self._begin_spell_targeting(
                PendingSpellTarget(
                    source_kind="inventory_slot",
                    slot_idx=slot_idx,
                    spell_id=str(spell.id),
                    spell_name=str(spell.name),
                    item_name=str(item.name),
                    cast_range=max(16.0, float(getattr(spell, "cast_range", 16.0) or 16.0)),
                )
            )
            return
        if eff_type == "unwind":
            if self.current_zone != "tomb" or not self.tomb_dungeon.can_unwind(self.tomb_scene.current_room_id):
                self.mmo.push_combat(
                    "Wizard's Unwind fizzles — there is no previous dungeon chamber to unwind to!",
                    rgb=(255, 168, 106),
                )
                return
            if not item.consume_charge():
                return
            allies_here = [
                am for am in self.active_monsters
                if am.is_player_ally and am.alive and not am.removed
            ]
            res = self.tomb_dungeon.unwind_room(self.tomb_scene.current_room_id, extra_allies=allies_here)
            self._apply_unwind_result(res)
            self.combat_vis.spawn_unwind_coil(self.player.x, self.player.y, self.player.z)
            dest_name = self.tomb_dungeon.get_room(res.to_room_id).name if res is not None else "Previous Chamber"
            msg = f"Invoked {spell.name}! Rewound party to {dest_name} and reset chamber ({item.charges}/{item.max_charges} left)!"
            self.inventory_ui.refresh()
            self.persist()
            self.mmo.push_combat(msg, rgb=(152, 226, 255))
            return
        if eff_type == "portal":
            reason = self.portal_blocked_reason()
            if reason is not None:
                self.mmo.push_combat(f"Wizard's Portal fizzles — {reason}", rgb=(255, 168, 106))
                return
            if not item.consume_charge():
                return
            self.combat_vis.spawn_portal_swirl(self.player.x, self.player.y, self.player.z)
            self._begin_portal_teleport()
            msg = f"Invoked {spell.name}! Blue force gathers around your party ({item.charges}/{item.max_charges} left)!"
            self.inventory_ui.refresh()
            self.persist()
            self.mmo.push_combat(msg, rgb=(152, 226, 255))
            return
        if not item.consume_charge():
            return
        if eff_type == "summon" and hasattr(spell, "spawn_summon"):
            if self.is_indoor_safe_zone:
                item.charges = min(item.max_charges, item.charges + 1)
                self.set_toast("Cannot summon creatures inside a peaceful sanctuary!", 2.6)
                return
            from assets.magic import enforce_totem_limit
            from assets.monsters.base import pick_companion_spawn_pos

            max_totems = int(getattr(spell, "max_active_totems", 0) or 0)
            replaced = (
                enforce_totem_limit(self.active_monsters, summoner_id="player", max_totems=max_totems)
                if max_totems > 0
                else []
            )
            sx, sz = pick_companion_spawn_pos(
                self.player.x,
                self.player.z,
                self.player.facing_deg,
                self.active_monsters,
                world=self.active_world,
                base_dist=2.4,
            )
            sy, _ = self.active_world.sample_ground(sx, sz)
            summoned, is_hostile = spell.spawn_summon(sx, sz, sy)
            self.active_monsters.append(summoned)
            if not is_hostile:
                if max_totems > 0:
                    rep_note = " (earlier totem fades)" if replaced else ""
                    msg = f"Cast {spell.name}! {summoned.name} is planted{rep_note} ({item.charges}/{item.max_charges} left)!"
                else:
                    msg = f"Cast {spell.name}! {summoned.name} rises to fight by your side ({item.charges}/{item.max_charges} left)!"
            else:
                msg = f"Cast {spell.name} — BACKFIRED! {summoned.name} broke free and attacks you! ({item.charges}/{item.max_charges} left)"
        elif eff_type == "healing":
            heal_amt = spell.roll_healing() if hasattr(spell, "roll_healing") else max(1, int(getattr(spell, "healing_max", 6)))
            before = self.combat.hp
            self.combat.hp = min(self.combat.max_hp, self.combat.hp + heal_amt)
            gained = self.combat.hp - before
            self.player_effects.apply_spell(spell, caster_name=item.name)
            self.player_aura_vis.update(
                self.player_effects,
                self.player.x,
                self.player.y,
                self.player.z,
                self.elapsed,
                visible=(not self.catch_book.is_open and not self.full_map.is_open),
            )
            msg = f"Invoked {spell.name} from {item.name} (+{gained} HP, {item.charges}/{item.max_charges} left)!"
        else:
            self.player_effects.apply_spell(spell, caster_name=item.name)
            allies_buffed = 0
            if str(getattr(spell, "target_type", "") or "").lower() == "all_allies":
                c_range = max(16.0, float(getattr(spell, "cast_range", 16.0) or 16.0))
                for am in self.active_monsters:
                    if not am.is_player_ally or not am.alive or am.removed:
                        continue
                    if math.hypot(am.x - self.player.x, am.z - self.player.z) <= c_range:
                        apply_beneficial_spell_to_monster(spell, am)
                        allies_buffed += 1
            self._sync_character_stats()
            self.player_aura_vis.update(
                self.player_effects,
                self.player.x,
                self.player.y,
                self.player.z,
                self.elapsed,
                visible=(not self.catch_book.is_open and not self.full_map.is_open),
            )
            ally_note = f" on party (+{allies_buffed} allies)" if allies_buffed > 0 else ""
            msg = f"Invoked {spell.name}{ally_note} from {item.name} ({item.charges}/{item.max_charges} left)!"
        self.inventory_ui.refresh()
        self.persist()
        self.mmo.push_combat(msg, rgb=(152, 226, 255))

    def _on_inventory_equip(self, _slot_idx: int, msg: str) -> None:
        if self.player_effects.is_stopped:
            self.set_toast("Frozen in time by Archmage's Stop!", 2.2)
            return
        self._sync_equipped_gear()
        if msg.startswith(("Equipped ", "Unequipped ")):
            self.mmo.push_combat(msg, rgb=(226, 214, 178))  # chat only, no toast
        else:
            self.set_toast(msg, 2.4)  # refusals (requirements, full pack) stay visible

    def _on_inventory_consume(self, slot_idx: int) -> None:
        """Use the consumable in a pack slot: food, potion or other item effect."""
        if self.player_effects.is_stopped:
            self.set_toast("Frozen in time by Archmage's Stop!", 2.2)
            return
        from assets.items import get_item

        peek = self.profile.inventory.get_slot(slot_idx)
        peek_item = get_item(peek.item_id) if peek is not None else None
        if peek is not None and spell_id_from_page(peek.item_id) is not None:
            self._read_spell_page(slot_idx, spell_id_from_page(peek.item_id))
            return
        if peek is not None and getattr(peek_item, "subtype", "") == "monster_card":
            ok, msg = self.profile.card_collection.deposit_from_inventory(self.profile.inventory, slot_idx)
            self.set_toast(msg, 2.8)
            if ok:
                self.inventory_ui.refresh()
                self.persist()
            return
        cd_info = getattr(peek_item, "potion_cooldown", None)
        if cd_info is not None:  # potions share per-group use cooldowns (no sickness)
            left = self.player_effects.cooldown_remaining(cd_info[0])
            if left > 0.0:
                self.set_toast(f"You can't drink another so soon ({left:.0f}s).", 1.8)
                return
        ok, msg, consumed = self.profile.inventory.consume_slot(slot_idx)
        if not ok or consumed is None:
            self.set_toast(msg, 2.2)
            return
        cat_item = get_item(consumed.item_id)
        if cd_info is not None:
            self.player_effects.start_cooldown(cd_info[0], cd_info[1])
        extra_msgs: list[str] = []
        brew_fx = cat_item.build_effect() if hasattr(cat_item, "build_effect") else None
        if brew_fx is not None:
            self.player_effects.apply_potion(brew_fx)
            self._sync_character_stats()
            extra_msgs.append(brew_fx.name)
        masked = self.cinder_life.note_consumed(consumed.item_id)
        if masked:
            extra_msgs.append(masked)
        spec = getattr(cat_item, "spec", None)
        if spec is not None and getattr(spec, "cleanse", False):
            cleansed = self.player_effects.cleanse()
            if cleansed:
                self._sync_character_stats()
                extra_msgs.append("cleansed " + ", ".join(cleansed))
        recharge_amt = int(getattr(cat_item, "staff_recharge", 0)) if cat_item is not None else 0
        if recharge_amt > 0:
            restored = self._recharge_staves_from_crystal(recharge_amt)
            if restored > 0:
                extra_msgs.append(f"+{restored} staff charges")
            else:
                extra_msgs.append("staves already full")
        heal_amt = int(getattr(cat_item, "heal_hp", 0)) if cat_item is not None else 0
        if heal_amt > 0:
            from assets.professions.alchemy import apply_restorative_heal

            p_tier = int(getattr(cat_item, "tier", 1) or 1)
            p_quint = bool(getattr(cat_item, "quintessence", False))
            p_rgb = tuple(getattr(cat_item, "liquid_rgb", (255, 180, 120)))
            new_hp, gained, ward_hp = apply_restorative_heal(
                self.combat.hp,
                self.combat.max_hp,
                heal_amt,
                tier=p_tier,
                quintessence=p_quint,
                potion_name=consumed.name,
                color_rgb=p_rgb,
                player_effects=self.player_effects if getattr(cat_item, "subtype", "") == "alchemy_potion" else None,
            )
            self.combat.hp = new_hp
            if ward_hp > 0:
                extra_msgs.append(f"+{ward_hp} Ward 10s")
            verb = "Ate" if getattr(cat_item, "subtype", "") == "dish" else "Drank"
            toast_msg = (
                f"{verb} {consumed.name} (+{gained} HP!)"
                if gained > 0
                else f"{verb} {consumed.name} (HP full)."
            )
        elif extra_msgs:
            verb = str(getattr(cat_item, "consume_verb", "") or "Drank")
            toast_msg = f"{verb} {consumed.name} ({'; '.join(extra_msgs)})."
        else:
            toast_msg = f"Used {consumed.name}."
        if heal_amt > 0 and extra_msgs:
            toast_msg += " (" + "; ".join(extra_msgs) + ")"
        self.inventory_ui.refresh()
        self.persist()
        self.set_toast(toast_msg, 2.4)

    def _on_inventory_drop_outside(self, slot_idx: int, pos: tuple[float, float]) -> bool:
        if self.spell_bar_ui.is_pointer_over():  # assign to the bar; the item stays in the pack
            return self.spell_bar_ui.drop_item(self.profile.inventory.get_slot(slot_idx))
        if self.explorer_trade_ui.is_open and self.explorer_trade_ui.is_pointer_over(pos):
            return self.explorer_trade_ui.receive_from_player_slot(slot_idx)
        if self.cooking_ui.is_open and self.cooking_ui.is_pointer_over():
            return self.cooking_ui.receive_from_player_slot(slot_idx)
        if self.merchant_shop_ui.is_open and self.merchant_shop_ui.is_pointer_over(pos):
            self.merchant_shop_ui.sell_player_slot(slot_idx)
            return True
        if self.mercenary_inv_ui.visible and self.mercenary_inv_ui.is_pointer_over():
            # Dragging a pack item onto the mercenary window transfers it like a right-click.
            return bool(self.mercenary_inv_ui.receive_from_player_slot(slot_idx))
        if self._pointer_over_any_item_window():
            return False
        # Dropped into the open game world: ask whether to throw the item away.
        return self._request_discard(self.profile.inventory, slot_idx)

    def _pointer_over_any_item_window(self) -> bool:
        return bool(
            self.inventory_ui.is_pointer_over()
            or self.mercenary_inv_ui.is_pointer_over()
            or self.modals.is_pointer_over_item_window()
            or self.spell_bar_ui.is_pointer_over()
        )

    def _on_merc_drop_outside(self, slot_idx: int, _pos: tuple[float, float]) -> bool:
        merc = self.active_mercenary
        if merc is None or not merc.alive:
            return False
        if self.inventory_ui.is_open and self.inventory_ui.is_pointer_over():
            # Dragging a merc bag item onto the player's pack window transfers it (mirror of pack -> merc).
            return bool(self.mercenary_inv_ui.send_to_player(slot_idx))
        if self._pointer_over_any_item_window():
            return False
        return self._request_discard(merc.inventory, slot_idx, owner=merc.name)

    def _request_discard(self, inv: Inventory, slot_idx: int, owner: str = "") -> bool:
        """Open the 'Throw away?' dialog for the item in `inv[slot_idx]` (player or mercenary bag)."""
        item = inv.get_slot(slot_idx)
        if item is None or self.discard_modal.is_open or self.split_modal.is_open:
            return False
        if inv is self.profile.inventory and self.player_effects.is_stopped:
            self.set_toast("Frozen in time by Archmage's Stop!", 2.2)
            return False
        if is_quest_item(item):
            self.set_toast(f"You should hold on to the {item.name}. It can wait in your stash.", 2.8)
            return False
        self._cancel_pending_split()
        self.discard_modal.open(inv, slot_idx, item, owner=owner)
        return True

    def _on_discard_cancel(self) -> None:
        self._split_click_suppress_until = time.monotonic() + 0.08
        self.mercenary_inv_ui._suppress_click_until = self._split_click_suppress_until

    def _on_discard_confirm(self, inv: Inventory, slot_idx: int, item: InventoryItem) -> None:
        """Destroy `item` for good (no ground drop) if it is still in the slot it was dragged from."""
        self._on_discard_cancel()
        if inv.get_slot(slot_idx) is not item:
            self.set_toast("That item is no longer there.", 2.0)
            return
        inv.remove_slot(slot_idx)
        qty = int(getattr(item, "quantity", 1))
        msg = f"Threw away {item.name}" + (f" x{qty}." if qty > 1 else ".")
        merc = self.active_mercenary
        if merc is not None and inv is merc.inventory:
            merc.sync_gear_stats()
            self.mercenary_inv_ui.refresh()
        else:
            self._sync_equipped_gear()
        self.inventory_ui.refresh()
        self.persist()
        self.set_toast(msg, 2.2)

    def _set_pending_split(self, pending: PendingSplit | None) -> None:
        self.pending_split = pending
        self.inventory_ui.set_pending_split(pending)
        self.mercenary_inv_ui.set_pending_split(pending)

    def _open_player_split_modal(self, slot_idx: int) -> bool:
        item = self.profile.inventory.get_slot(slot_idx)
        if item is None or item.quantity <= 1:
            return False
        self._cancel_pending_split()
        self.split_modal.open(self.profile.inventory, slot_idx, item)
        return True

    def _open_merc_split_modal(self, slot_idx: int) -> bool:
        merc = self.active_mercenary
        if merc is None or not merc.alive:
            return False
        item = merc.inventory.get_slot(slot_idx)
        if item is None or item.quantity <= 1:
            return False
        self._cancel_pending_split()
        self.split_modal.open(merc.inventory, slot_idx, item)
        return True

    def _on_split_modal_confirm(self, src_inv: Inventory, src_slot: int, amount: int) -> None:
        self._split_click_suppress_until = time.monotonic() + 0.08
        self.mercenary_inv_ui._suppress_click_until = self._split_click_suppress_until
        if amount <= 0:
            self._set_pending_split(None)
            return
        item = src_inv.get_slot(src_slot)
        if item is None or amount > item.quantity:
            self._set_pending_split(None)
            return
        self._set_pending_split(
            PendingSplit(
                source_inv=src_inv,
                source_slot=src_slot,
                amount=amount,
                item_id=item.item_id,
                item_name=item.name,
                icon_key=item.icon_key,
            )
        )
        self.set_toast(f"Selected {amount}x {item.name} — left-click a slot to place.", 2.4)

    def _on_split_modal_cancel(self) -> None:
        self._split_click_suppress_until = time.monotonic() + 0.08
        self.mercenary_inv_ui._suppress_click_until = self._split_click_suppress_until
        self._set_pending_split(None)

    def _cancel_pending_split(self) -> None:
        if self.pending_split is not None:
            self._set_pending_split(None)

    def _place_split_in_inventory(self, dst_inv: Inventory, dst_slot: int) -> bool:
        if self.pending_split is None:
            return False
        p = self.pending_split
        ok, msg = split_stack_to_slot(p.source_inv, p.source_slot, dst_inv, dst_slot, p.amount)
        self._split_click_suppress_until = time.monotonic() + 0.08
        self.mercenary_inv_ui._suppress_click_until = self._split_click_suppress_until
        if ok:
            self._set_pending_split(None)
            self._sync_equipped_gear()
            self._sync_mercenary_visual()
            self.inventory_ui.refresh()
            if self.mercenary_inv_ui.visible:
                self.mercenary_inv_ui.refresh()
            self.persist()
            self.set_toast(msg, 2.0)
        else:
            self.set_toast(msg, 2.2)
        return True

    def _sell_pending_split(self) -> None:
        """Sell the split substack held on the cursor to the open vendor."""
        p = self.pending_split
        if p is None:
            return
        self._split_click_suppress_until = time.monotonic() + 0.08
        self.mercenary_inv_ui._suppress_click_until = self._split_click_suppress_until
        self.merchant_shop_ui.sell_inventory_slot(p.source_inv, p.source_slot, p.amount)
        self._set_pending_split(None)
        self.inventory_ui.refresh()
        if self.mercenary_inv_ui.visible:
            self.mercenary_inv_ui.refresh()
        self.persist()

    def _place_split_in_player_slot(self, slot_idx: int) -> bool:
        return self._place_split_in_inventory(self.profile.inventory, slot_idx)

    def _place_split_in_merc_slot(self, slot_idx: int) -> bool:
        merc = self.active_mercenary
        if merc is None or not merc.alive:
            self._cancel_pending_split()
            return False
        return self._place_split_in_inventory(merc.inventory, slot_idx)

    def _on_inventory_double_click_override(self, slot_idx: int) -> bool:
        if self.explorer_trade_ui.is_open:
            return self.explorer_trade_ui.receive_from_player_slot(slot_idx)
        if self.merchant_shop_ui.is_open:
            self.merchant_shop_ui.sell_player_slot(slot_idx)
            return True
        return False

    # ------------------------------------------------------------------ cosmetic familiar (pet)
    def _pet_ground(self, x: float, z: float, ref_y: float) -> tuple[float, bool]:
        w = self.active_world
        if w is None:
            return ref_y, False
        if hasattr(w, "sample_ground_3d"):
            return w.sample_ground_3d(x, z, ref_y)
        return w.sample_ground(x, z)

    def _pet_collide(self, x: float, z: float, y: float) -> tuple[float, float]:
        w = self.active_world
        if w is None:
            return x, z
        if hasattr(w, "resolve_collisions_3d"):
            return w.resolve_collisions_3d(x, z, y)
        return w.resolve_collisions(x, z)

    def _rebuild_pet_visual(self) -> None:
        if self._pet_vis is not None:
            self._pet_vis.destroy()
            self._pet_vis = None
        if self.pets.pet is not None:
            self._pet_vis = PetVisual(self.pets.pet)

    def _pet_zone_key(self) -> str:
        """Distinct key per zone (and per tomb chamber) so room transitions snap the familiar beside the player."""
        if self.current_zone == "tomb" and self._tomb_scene is not None:
            return f"tomb:{self.active_dungeon_theme}:{self._tomb_scene.current_room_id}"
        return self.current_zone

    def _snap_pet_to_player(self) -> None:
        if self.pets.pet is None:
            return
        p = self.player
        self.pets.snap(
            p.x, p.y, p.z, p.facing_deg, self._pet_ground, self._pet_collide, zone_key=self._pet_zone_key()
        )
        if self._pet_vis is not None:
            self._pet_vis.update(0.0, self.elapsed, visible=not self._is_tavern_cards_active())

    def _set_active_pet(self, pet_id: str, *, announce: bool) -> bool:
        """Summon/dismiss via the pet manager; keeps profile state + visual in sync. Returns True if a pet is active."""
        p = self.player
        active = self.pets.toggle(
            pet_id, p.x, p.y, p.z, p.facing_deg, self._pet_ground, zone_key=self._pet_zone_key(),
            collide=self._pet_collide,
        )
        self.profile.active_pet = self.pets.active_pet_id
        if active:
            self.profile.pets_discovered.add(pet_id)
        self._rebuild_pet_visual()
        if announce:
            spec = PET_SPEC_BY_ID[pet_id]
            label = spec.nickname
            if not active:
                verb = "curls back up in its charm."
            else:
                verb = "trots to your side." if spec.locomotion == "ground" else "flutters to your side."
            self.mmo.push_system(f"{label} {verb}", rgb=(255, 196, 214))
        self.persist()
        return active

    def _on_use_pet_item(self, slot_idx: int) -> bool:
        """Double/right-click on a pet charm in the pack: call or dismiss that pet. True if the item was a pet charm."""
        item = self.profile.inventory.get_slot(slot_idx)
        spec = pet_spec_for_item_id(getattr(item, "item_id", None)) if item is not None else None
        if spec is None:
            return False
        self._set_active_pet(spec.pet_id, announce=True)
        return True

    def _update_pet(self, dt: float) -> None:
        if not self._pet_restored:
            self._pet_restored = True
            pid = self.profile.active_pet
            if pid and owns_pet_item(self.profile.inventory, pid):
                p = self.player
                self.pets.summon(
                    pid, p.x, p.y, p.z, p.facing_deg, self._pet_ground, zone_key=self._pet_zone_key(),
                    collide=self._pet_collide,
                )
                self._rebuild_pet_visual()
            elif pid:
                self.profile.active_pet = ""
        pet = self.pets.pet
        if pet is None:
            return
        # Sold/dropped/stashed the charm -> the pet quietly goes home (checked ~1x/s, not per frame).
        self._pet_check_timer += dt
        if self._pet_check_timer >= 1.0:
            self._pet_check_timer = 0.0
            if not owns_pet_item(self.profile.inventory, pet.spec.pet_id):
                self.pets.dismiss()
                self.profile.active_pet = ""
                self._rebuild_pet_visual()
                self.persist()
                return
        p = self.player
        self.pets.update(
            dt, p.x, p.y, p.z, p.facing_deg, self._pet_ground, self._pet_collide, zone_key=self._pet_zone_key()
        )
        if self._pet_vis is not None:
            self._pet_vis.update(dt, self.elapsed, visible=not self._is_tavern_cards_active())

    def _on_explorer_menu_closed(self) -> None:
        pass

    def _on_explorer_talk(self, sp) -> None:
        if sp is None:
            return
        phase_name = "Night" if (self.time_of_day < 6.0 or self.time_of_day >= 20.0) else "Day"
        self.mmo.talk_to_explorer(sp, self.player.x, self.player.z, phase_name=phase_name)

    def _on_explorer_trade(self, sp) -> None:
        if sp is None:
            return
        now = self.mmo.elapsed
        if trade_cooldown_remaining(sp, now) > 0.0:
            line = pester_during_cooldown(sp, now)
            self._trader_say(sp, line)
            return
        accepted, refusal = roll_trade_initiation(sp)
        if not accepted:
            start_trade_cooldown(sp, now)
            self._trader_say(sp, refusal)
            return
        session = ExplorerTradeSession(
            sp,
            self.profile.inventory,
            self.profile.currency,
            card_stock=self.profile.emergence.explorer_cards,
        )
        sp.interact_hold_until = self.mmo.elapsed + 60.0
        self._present_trade_session(session)

    def _present_trade_session(self, session) -> None:
        """Open the shared two-sided trade window (explorers and the Greenwood Fence) beside the pack."""
        self._inv_pre_trade_state = (
            self.inventory_ui.is_open,
            float(self.inventory_ui.root.x),
            float(self.inventory_ui.root.y),
        )
        self.inventory_ui.root.x = 0.34
        self.inventory_ui.root.y = 0.02
        self.inventory_ui.set_tabs_locked(True)
        if not self.inventory_ui.is_open:
            self.inventory_ui.open()
        else:
            self.inventory_ui.refresh()
        self.explorer_trade_ui.open(session)

    def _on_card_match_result(self, match) -> str | None:
        """Career credit and Pinecrest Card Cup progression after a finished match; returns the cup line to show at the table."""
        kind, _, handle = str(match.opponent_id).partition(":")
        if kind == "tourney":
            tourney = self.profile.emergence.card_tournament
            msg, reward = tourney.report_player_match(
                self.profile.emergence,
                won=(match.winner == "player"),
                drawn=(match.winner == "draw"),
                calendar=self.world_history.calendar,
            )
            if reward is not None:
                from core.card_catalog import CARD_CATALOG

                self.profile.currency.add(reward.copper)
                self.profile.card_collection.add_card(reward.card_species_id, holo=reward.card_holo, qty=1)
                spec = CARD_CATALOG[reward.card_species_id]
                prize_msg = (
                    f"{msg} Won {reward.copper}c and a Holographic {spec.name} Card!"
                )
                self.world_history.record(
                    f"The traveler won Edition #{reward.edition} of The Pinecrest Card Cup!",
                    category="inn",
                    importance=2,
                )
                self._note_mail_deed("card_cup", f"The Pinecrest Card Cup (#{reward.edition})", "valley")
                self.set_toast(prize_msg, 5.5)
                self.mmo.push_system(prize_msg, rgb=(255, 224, 118))
                msg = prize_msg
            else:
                self.set_toast(msg, 4.5)
                self.mmo.push_system(
                    msg,
                    rgb=(166, 244, 184) if match.winner == "player" else (244, 168, 148),
                )
            self.profile.emergence.visitor_version += 1
            self.tavern_data.sync_visiting_explorer()
            self.persist()
            return msg
        if match.winner != "opponent" or kind != "explorer":
            return None
        for line in self.profile.emergence.careers.note_card_win(handle):
            self.world_history.record(line, category="inn", importance=1)
        return None

    def _on_explorer_trade_outcome(self, sp, outcome: str, msg: str) -> None:
        if isinstance(sp, FenceStall):
            if outcome in ("completed", "declined"):
                self.mmo.push_dialogue(FENCE_NAME, "Hollow Tree Fortress", msg, rgb=(226, 214, 168))
            if outcome == "completed":
                self.persist()
            return
        if sp is not None and outcome in ("completed", "declined"):
            self._trader_say(sp, msg, duration=4.2)

    def _on_explorer_trade_closed(self) -> None:
        self.inventory_ui.set_tabs_locked(False)
        if self._inv_pre_trade_state is not None:
            was_open, old_x, old_y = self._inv_pre_trade_state
            self._inv_pre_trade_state = None
            self.inventory_ui.root.x = old_x
            self.inventory_ui.root.y = old_y
            if not was_open and self.inventory_ui.is_open:
                self.inventory_ui.close()

    def _perform_wave_emote(self) -> None:
        """Execute the shared `/wave` emote sequence and notify nearby explorers."""
        from assets.npcs.mmo_sim import ChatMessage

        if self.player_effects.is_stopped:
            self.set_toast("Frozen in time by Archmage's Stop!", 2.0)
            return
        self.fishing.cancel()
        self.mining.cancel()
        if (
            self.combat.is_weapon_visibly_drawn
            and bool(getattr(self.combat.weapon, "two_handed", False))
            and not bool(getattr(self.combat.weapon, "dual_wield", False))
        ):
            self.combat.sheath_weapon()
            self._sync_player_weapon_grip()
            self.player.set_emote(
                "wave",
                two_handed_wave=True,
                on_wave_unsheath=self.combat.unsheath_weapon,
            )
        else:
            if self.player.wave_two_handed_sequence or self.player.bow_sheath_sequence:
                self.player.clear_emote(restore_weapon=True)
            self._sync_player_weapon_grip()
            self.player.set_emote("wave")
        self.mmo.push_chat(
            ChatMessage(
                sender="",
                biome="Emote",
                text="You wave cheerfully.",
                rgb=(248, 214, 134),
                is_system=True,
                channel="general",
            )
        )
        self.mmo.notify_local_player_emote("wave", self.player.x, self.player.z)
        if self.current_zone == "tavern":
            self._tavern_patrons_wave_back()

    def _tavern_patrons_wave_back(self) -> None:
        """Let nearby inn patrons answer the player's wave."""
        _, replies = self.tavern_data.wave_at_npcs(self.player.x, self.player.y, self.player.z, self.elapsed)
        for npc, line in replies:
            self.mmo.push_dialogue(npc.name, "Tavern", line, rgb=(248, 226, 168))

    def _on_explorer_wave(self, _sp) -> None:
        self._perform_wave_emote()

    def _open_active_merchant_shop(self) -> None:
        npc = self._active_merchant
        name = npc.name if npc is not None else "Master Garrick"
        purse = npc.purse if npc is not None else None
        shop_id = getattr(npc, "shop_id", "faire_weapons") if npc is not None else "faire_weapons"
        if shop_id == "faire_mercenaries":
            self.mercenary_hire_ui.show()
            return
        # Open player inventory on the right side for side-by-side bartering!
        self._inv_pre_shop_state = (
            self.inventory_ui.is_open,
            float(self.inventory_ui.root.x),
            float(self.inventory_ui.root.y),
        )
        self.inventory_ui.root.x = 0.34
        self.inventory_ui.root.y = 0.02
        self.inventory_ui.set_tabs_locked(True)
        if not self.inventory_ui.is_open:
            self.inventory_ui.open()
        else:
            self.inventory_ui.refresh()
        self.merchant_shop_ui.open(merchant_name=name, merchant_purse=purse, shop_id=shop_id)

    def _on_merchant_shop_closed(self) -> None:
        self.inventory_ui.set_tabs_locked(False)
        if self._inv_pre_shop_state is not None:
            was_open, old_x, old_y = self._inv_pre_shop_state
            self._inv_pre_shop_state = None
            self.inventory_ui.root.x = old_x
            self.inventory_ui.root.y = old_y
            if not was_open and self.inventory_ui.is_open:
                self.inventory_ui.close()

    def _merchant_venue(self) -> str:
        """Chat/history location tag for the merchant currently being traded with."""
        if self.current_zone == "castle":
            return "Crownwatch Castle"
        if self.current_zone == "cinder_city":
            return "Old Cinderstead"
        site = SITE_BY_ZONE.get(self.current_zone)
        if site is not None:
            return site.name
        if getattr(self._active_merchant, "role", "") == "jester":
            return f"the Jester's pitch ({getattr(self.world_data, 'jester_stop_label', 'on the road')})"
        from assets.npcs.vendors import home_place_label

        return home_place_label(getattr(self._active_merchant, "npc_id", "")) or "Grand Merchant Faire"

    def _talk_to_active_merchant(self) -> None:
        npc = self._active_merchant
        if npc is None:
            return
        line = self._npc_talk_line(npc)
        npc.chat_text = line
        npc.chat_until = self.elapsed + 5.5
        self.mmo.push_dialogue(npc.name, self._merchant_venue(), line, rgb=(252, 230, 178))

    def _merchant_order_label(self, shop_id: str) -> str | None:
        if shop_id == "faire_mercenaries":
            sr = self.profile.emergence.caravans.supply_run
            if sr is None:
                return "Supply Run"
            return "Collect Run" if sr.status == "ready" else f"Run ({max(1, int(round(sr.hours_left)))}h)"
        wo = self.profile.emergence.work_orders
        if wo.spec_for(shop_id) is None:
            return None
        existing = wo.order_for_shop(shop_id)
        if existing is None:
            return "Commission"
        if existing.status == "ready":
            return "Collect Order"
        return f"Order ({max(1, int(round(existing.hours_left)))}h)"

    def _merchant_bounty_label(self, shop_id: str) -> str | None:
        if shop_id == "faire_mercenaries":
            cv = self.profile.emergence.caravans.caravan
            if cv is None:
                return "Caravan"
            return "Collect Caravan" if cv.status == "ready" else f"Caravan ({max(1, int(round(cv.hours_left)))}h)"
        em = self.profile.emergence
        bounty = em.work_orders.active_bounty(shop_id, em.market)
        if bounty is None:
            return None
        good, _idx = bounty
        return f"Bounty: {good.title()}"

    def _confirm_side_job(self, title: str, description: str, proceed) -> None:
        """Describe a side job in a yes/no dialog first; `proceed()` (which checks items/coin) runs only on Yes."""
        if self.side_job_modal.is_open:
            return
        self.side_job_modal.open(title, description, proceed)

    def _handle_active_merchant_order(self) -> None:
        """Supply Run / Commission row: explain a NEW job first; collecting or in-progress jobs go straight through."""
        npc = self._active_merchant
        if npc is None:
            return
        em = self.profile.emergence
        if npc.shop_id == "faire_mercenaries":
            if em.caravans.supply_run is None:
                from core.caravans import SUPPLY_RUN_FEE, SUPPLY_RUN_HOURS

                self._confirm_side_job(
                    "Supply Run",
                    f"Send scouts to gather ore, herbs, fish, or hides for you. It costs {format_copper(SUPPLY_RUN_FEE)} and takes "
                    f"about {int(SUPPLY_RUN_HOURS)} hours; the haul depends on how plentiful the land is. "
                    "Come back to collect it. Send a Supply Run?",
                    self._do_active_merchant_order,
                )
                return
        else:
            spec = em.work_orders.spec_for(npc.shop_id)
            if spec is not None and em.work_orders.order_for_shop(npc.shop_id) is None:
                from core.work_orders import order_hours

                goods = ", ".join(f"{q}x {g}" for g, q in spec.inputs)
                what = "a batch of elixirs" if spec.output_kind == "elixirs" else "a one-of-a-kind crafted item"
                self._confirm_side_job(
                    "Commission",
                    f"Hire {spec.vendor_name} to craft {what}. You supply {goods} from your pack plus a "
                    f"{format_copper(spec.fee_copper)} fee. It takes about {order_hours(spec)} hours; "
                    "come back to collect it. Place a Commission?",
                    self._do_active_merchant_order,
                )
                return
        self._do_active_merchant_order()

    def _do_active_merchant_order(self) -> None:
        npc = self._active_merchant
        if npc is None:
            return
        em = self.profile.emergence
        if npc.shop_id == "faire_mercenaries":
            cv = em.caravans
            if cv.supply_run is not None:
                ok, msg = cv.collect("supply", self.profile.inventory, self.profile.currency)
            else:
                has_merc = bool(self.active_mercenary is not None and self.active_mercenary.alive)
                ok, msg = cv.dispatch_supply_run(self.profile.currency, ecology=em.ecology, has_escort=has_merc)
            if ok:
                self.inventory_ui.refresh()
                self.persist()
            self.set_toast(msg, 3.2)
            return
        wo = em.work_orders
        existing = wo.order_for_shop(npc.shop_id)
        if existing is not None:
            ok, msg, _item = wo.collect_order(npc.shop_id, self.profile.inventory)
            if ok:
                self.inventory_ui.refresh()
                self.persist()
            self.set_toast(msg, 3.0)
            return
        order, msg = wo.place_order(
            npc.shop_id,
            self.profile.inventory,
            self.profile.currency,
            market=em.market,
        )
        if order is not None:
            self.inventory_ui.refresh()
            self.persist()
        self.set_toast(msg, 3.0)

    def _merchant_service_labels(self, shop_id: str) -> list[tuple[str, str]]:
        """Counter services (`VendorProfile.services`) offered at `shop_id`, as `(service_id, label)` rows."""
        from core import vendor_services as vs

        rows: list[tuple[str, str]] = []
        if shop_id == "faire_mercenaries":
            rows.append(("trade_charters", "Trade Charters"))
        for sid in vs.services_for_shop(shop_id):
            if sid == vs.POTION_AGING:
                rows.append((sid, vs.aging_label(self.profile.inventory)))
        return rows

    def _handle_active_merchant_service(self, service_id: str) -> None:
        from core import vendor_services as vs

        npc = self._active_merchant
        if npc is not None and service_id == "trade_charters" and getattr(npc, "shop_id", "") == "faire_mercenaries":
            self._open_holdings_ledger("trade", ("trade",))
            return
        if npc is None or service_id not in vs.services_for_shop(getattr(npc, "shop_id", "")):
            return
        if service_id == vs.POTION_AGING:
            ok, msg = vs.age_potion(
                self.profile.inventory,
                self.profile.currency,
                market=self.profile.emergence.market,
                merchant_purse=npc.purse,
                vendor_name=npc.name,
            )
            if ok:
                self.profile.npc_purses[npc.npc_id] = npc.purse.total_copper
                self.inventory_ui.refresh()
                self.inventory_ui.refresh_currency()
                self.persist()
            self.set_toast(msg, 3.2)

    def _handle_active_merchant_bounty(self) -> None:
        """Caravan / Shortage Bounty row: explain a NEW job first; collecting or in-progress jobs go straight through."""
        npc = self._active_merchant
        if npc is None:
            return
        em = self.profile.emergence
        if npc.shop_id == "faire_mercenaries":
            if em.caravans.caravan is None:
                from core.caravans import CARAVAN_HOURS, CARAVAN_STAKE

                self._confirm_side_job(
                    "Trade Caravan",
                    f"Stake {format_copper(CARAVAN_STAKE)} on a wagon hauling regional goods to the Faire. It takes about "
                    f"{int(CARAVAN_HOURS)} hours and pays back more when prices are high, but raiders or storms can "
                    "ambush or delay it (a hired mercenary halves the risk). Send a Caravan?",
                    self._do_active_merchant_bounty,
                )
                return
        else:
            bounty = em.work_orders.active_bounty(npc.shop_id, em.market)
            if bounty is not None:
                from core.work_orders import BOUNTY_QTY

                good = str(bounty[0])
                self._confirm_side_job(
                    "Shortage Bounty",
                    f"{npc.name} is short on {good}. Hand over {BOUNTY_QTY} units of {good} from your pack "
                    "for coin and Guild Deed points, and the market shortage eases. Turn in the bounty?",
                    self._do_active_merchant_bounty,
                )
                return
        self._do_active_merchant_bounty()

    def _do_active_merchant_bounty(self) -> None:
        npc = self._active_merchant
        if npc is None:
            return
        em = self.profile.emergence
        if npc.shop_id == "faire_mercenaries":
            cv = em.caravans
            if cv.caravan is not None:
                ok, msg = cv.collect("caravan", self.profile.inventory, self.profile.currency)
            else:
                has_merc = bool(self.active_mercenary is not None and self.active_mercenary.alive)
                ok, msg = cv.dispatch_caravan(self.profile.currency, market=em.market, has_escort=has_merc)
            if ok:
                self.inventory_ui.refresh()
                self.persist()
            self.set_toast(msg, 3.2)
            return
        ok, msg, _reward = em.work_orders.fulfill_bounty(
            npc.shop_id,
            self.profile.inventory,
            self.profile.currency,
            em.market,
            guilds=em.guilds,
        )
        if ok:
            self.inventory_ui.refresh()
            self.persist()
        self.set_toast(msg, 3.0)

    def _recharge_active_merchant_staves(self) -> None:
        from ui.merchant_shop_ui import recharge_player_staves

        npc = self._active_merchant
        purse = npc.purse if npc is not None else None
        ok, msg, restored = recharge_player_staves(
            self.profile.inventory,
            self.profile.currency,
            merchant_purse=purse,
            copper_per_charge=1,
        )
        if ok:
            if npc is not None:
                self.profile.npc_purses[npc.npc_id] = npc.purse.total_copper
                reply = f"A touch of focus crystal and a steady chant — {restored} arcane charge(s) restored!"
                npc.chat_text = reply
                npc.chat_until = self.elapsed + 5.2
                self.mmo.push_dialogue(npc.name, self._merchant_venue(), reply, rgb=(188, 236, 255))
            self.inventory_ui.refresh()
            self.inventory_ui.refresh_currency()
            self.persist()
            self.set_toast(msg, 3.2)
        else:
            if npc is not None:
                npc.chat_text = msg
                npc.chat_until = self.elapsed + 4.5
                self.mmo.push_dialogue(npc.name, self._merchant_venue(), msg, rgb=(252, 230, 178))
            self.set_toast(msg, 3.0)

    def _on_merchant_item_purchased(self, item, msg: str) -> None:
        self.profile.emergence.market.note_player_trade(item, int(getattr(item, "quantity", 1) or 1), sold_by_player=False)
        self.profile.emergence.item_market.note_player_trade(item, int(getattr(item, "quantity", 1) or 1), sold_by_player=False)
        if self._active_merchant is not None:
            self.profile.npc_purses[self._active_merchant.npc_id] = self._active_merchant.purse.total_copper
            from assets.npcs.vendors import note_consignment_sold

            note_consignment_sold(self._active_merchant.npc_id, str(getattr(item, "item_id", "")))
        self.inventory_ui.refresh()
        self.inventory_ui.refresh_currency()
        self.persist()
        self.mmo.push_system(msg)
        if self._active_merchant is not None:
            thanks = f"A fine choice! May that {item.name} serve you well on the road."
            self._active_merchant.chat_text = thanks
            self._active_merchant.chat_until = self.elapsed + 5.0
            self.mmo.push_dialogue(self._active_merchant.name, self._merchant_venue(), thanks, rgb=(252, 230, 178))
        self.world_history.record(f"You purchased a {item.name} at the {self._merchant_venue()}.", category="trade")

    def _on_merchant_item_sold(self, item, msg: str) -> None:
        self.profile.emergence.market.note_player_trade(item, int(getattr(item, "quantity", 1) or 1), sold_by_player=True)
        _holder = getattr(self._active_merchant, "npc_id", None)
        self.profile.emergence.item_market.note_player_trade(
            item, int(getattr(item, "quantity", 1) or 1), sold_by_player=True, holder=_holder
        )
        if self._active_merchant is not None:
            self.cinder_life.note_sale(self._active_merchant.npc_id, item)
            self.profile.npc_purses[self._active_merchant.npc_id] = self._active_merchant.purse.total_copper
        self._sync_equipped_gear()
        self.inventory_ui.refresh()
        self.inventory_ui.refresh_currency()
        self.persist()
        self.mmo.push_system(msg)
        if self._active_merchant is not None:
            thanks = f"Pleasure doing business! I'll take that {item.name} off your hands."
            self._active_merchant.chat_text = thanks
            self._active_merchant.chat_until = self.elapsed + 5.0
            self.mmo.push_dialogue(self._active_merchant.name, self._merchant_venue(), thanks, rgb=(252, 230, 178))
        self.world_history.record(f"You sold a {item.name} at the {self._merchant_venue()}.", category="trade")

    def _order_castle_drink(self, drink) -> None:
        """Buy a drink at the castle's Crown & Tankard: small heal plus an optional timed buff."""
        if not self.profile.currency.spend(drink.price_copper):
            self.set_toast(f"Marta shakes her head: a {drink.name} is {drink.price_copper}c, and your purse is light.", 3.0)
            return
        self.inventory_ui.refresh_currency()
        if drink.heal_hp > 0:
            self.combat.hp = min(self.combat.max_hp, self.combat.hp + drink.heal_hp)
        if drink.buff_name and drink.buff_seconds > 0.0:
            self.player_effects.active[f"castle_{drink.drink_id}"] = ActiveSpellEffect(
                spell_id=f"castle_{drink.drink_id}",
                name=drink.buff_name,
                effect_type="regen" if drink.regen_tick_hp > 0 else "buff",
                remaining_s=drink.buff_seconds,
                duration_s=drink.buff_seconds,
                dispellable=True,
                is_debuff=False,
                damage_bonus=drink.damage_bonus,
                speed_multiplier=drink.speed_multiplier,
                regen_tick_hp=drink.regen_tick_hp,
                color_rgb=(232, 170, 72),
                core_rgb=(255, 228, 160),
                icon_style="green_cross" if drink.regen_tick_hp > 0 else "red_orb",
                caster_name="Marta",
            )
            self._sync_character_stats()
        line = f"One {drink.name}, coming up! {drink.blurb}"
        for npc in self.castle_data.npcs:
            if npc.npc_id == "castle_barkeep_marta":
                npc.chat_text = line
                npc.chat_until = self.elapsed + 5.0
        self.mmo.push_dialogue("Marta", "Crownwatch Castle", line, rgb=(252, 226, 170))
        extra = f" + {drink.buff_name} ({int(drink.buff_seconds // 60)} min)" if drink.buff_name else ""
        self.set_toast(f"Drank a {drink.name} (-{drink.price_copper}c): +{drink.heal_hp} HP{extra}", 3.4)
        self.persist()

    def enter_fortress(self) -> None:
        self.enter_interior("fortress")

    def enter_castle(self) -> None:
        self.enter_interior("castle")

    def _open_fortress_chest(self) -> None:
        if self.fortress_data.chest_looted:
            self.set_toast("The Forestmen treasure chest is empty for now.", 2.4)
            return
        self.fortress_data.chest_looted = True
        if self.fortress_scene is not None:
            self.fortress_scene.sync_chest()
        loot_c = random.randint(25, 45)
        self.profile.currency.add(loot_c)
        self.inventory_ui.refresh_currency()
        from assets.items import make_inventory_item

        fm_sh = make_inventory_item("forestmans_shield")
        added_sh = self.profile.inventory.add_item(fm_sh) is not None
        if added_sh and getattr(self, "inventory_ui", None) is not None:
            self.inventory_ui.refresh()
        sh_note = f" and {fm_sh.name}" if added_sh else ""
        self.profile.emergence.record_event(f"Someone raided the hidden Forestmen chest inside Hollow Tree Fortress (+{loot_c}c{sh_note})")
        self.world_history.record(f"Looted {format_copper(loot_c)}{sh_note} from the Hollow Tree Fortress treasure chest.", category="discovery")
        self._note_mail_deed("hollow_raid", "Hollow Tree Fortress", "dark_forest")
        self.mmo.push_combat(f"Looted {format_copper_long(loot_c)}{sh_note}", rgb=(255, 224, 118))
        self.persist()
        self.set_toast(f"Opened the Forestmen Treasure Chest! Found +{format_copper(loot_c)}{sh_note}!", 3.8)
        self._maybe_mercenary_remark("loot_chest", chance=0.55, cooldown_s=9.0)

    def _refresh_quest_log_ui(self) -> None:
        if self.inventory_ui.is_open:
            self.inventory_ui.quest_page.refresh(self.quest_log)

    def _handle_notice_board_slot(self, idx: int) -> None:
        act = self.notice_board_ui.slot_action(idx)
        if act is None:
            return
        kind, payload = act
        if kind == "turn_in":
            ok, msg, _q = self.profile.emergence.turn_in_notice(str(payload), self.quest_log, self.profile.currency)
            if ok:
                self._award_experience(self.profile.emergence.last_claimed_xp, persist=False)
                self.persist()
                self.inventory_ui.refresh_currency()
                self._refresh_quest_log_ui()
                self.notice_board_ui.refresh(self.profile.emergence, quest_log=self.quest_log)
                self._maybe_mercenary_remark("notice_claimed", chance=0.60, cooldown_s=8.0)
            self.set_toast(msg, 3.6)
        elif kind == "accept":
            ok, msg, _q = self.profile.emergence.accept_notice(int(payload), self.quest_log)
            if ok:
                self.persist()
                self._refresh_quest_log_ui()
                self.notice_board_ui.refresh(self.profile.emergence, quest_log=self.quest_log)
            self.set_toast(msg, 3.6)

    def _read_fortress_notes(self) -> None:
        notes = self.profile.emergence.generate_fortress_explorer_notes()
        self.fortress_notes_ui.open(notes)
        prog_q, done_msgs = self.quest_log.record_delivery("fortress_notes", "Hollow Tree Fortress")
        if prog_q:
            self._refresh_quest_log_ui()
            self.persist()
        if done_msgs:
            q = done_msgs[0]
            self.set_toast(f"Quest Complete: {q.title}! {story_quests.turn_in_verb(self.quest_log, q)} {q.turn_in_label} to turn in.", 4.0)

    def _pay_forestman_toll(self) -> None:
        cost = ForestmanTollUI.TOLL_COPPER
        if not self.profile.currency.spend(cost):
            self._refuse_forestman_toll()
            return
        self.inventory_ui.refresh_currency()
        self.player_effects.active["greenwood_favor"] = ActiveSpellEffect(
            spell_id="greenwood_favor",
            name="Greenwood Favor",
            effect_type="buff",
            remaining_s=300.0,
            duration_s=300.0,
            dispellable=True,
            is_debuff=False,
            speed_multiplier=1.15,
            color_rgb=(74, 224, 122),
            core_rgb=(194, 255, 210),
            icon_style="green_cross",
            aura_style="rising_rings",
            caster_name="Forestman",
        )
        self._sync_character_stats()
        _, _gw_line = self.profile.emergence.factions.adjust("greenwood", 5, reason="paid the Toll of the Greenwood")
        if _gw_line:
            self.world_history.record(_gw_line, category="world", importance=2)
        self.profile.emergence.record_event(
            "A traveler paid the Toll of the Greenwood to Forestmen scouts in Dark Forest",
            origin_biome="dark_forest",
        )
        self.mmo.push_dialogue(
            "Forestman Scout",
            "Dark Forest",
            "Much obliged, friend! May the canopy hide your steps — Greenwood Favor be with you!",
            rgb=(168, 242, 174),
        )
        self.persist()
        self.set_toast(f"Paid {cost}c Toll — gained Greenwood Favor (+15% Speed, 5 min)!", 3.8)

    def _approach_fence(self) -> None:
        """[F] at the Greenwood Fence: thieves are there only at night; first visit of a night asks the door fee."""
        bm = self.profile.emergence.black_market
        if not bm.is_open(self.time_of_day):
            self.mmo.push_dialogue("Woodsman", "Hollow Tree Fortress", random.choice(_FENCE_CLOSED_LINES), rgb=(190, 206, 176))
            return
        if bm.has_pass():
            self._open_fence_trade()
            return
        factions = self.profile.emergence.factions
        with_vex = knows_the_crew(self.active_mercenary)
        full = door_fee_copper(factions)
        fee = door_fee_copper(factions, with_vex=with_vex)
        if self.profile.currency.total_copper < fee:
            price = f"{fee}c, and that's half, because Vex is with you" if with_vex else f"{fee}c"
            self.mmo.push_dialogue(
                FENCE_NAME,
                "Hollow Tree Fortress",
                f"No coin, no looking. The door costs {price}. Come back when your purse isn't empty.",
                rgb=(226, 214, 168),
            )
            return
        self.fence_fee_ui.open(fee, vex_fee_text(fee, full) if with_vex else None)

    def _pay_fence_fee(self) -> None:
        fee = self.fence_fee_ui.fee_copper  # charge exactly what the prompt quoted
        if not self.profile.currency.spend(fee):
            self._refuse_fence_fee()
            return
        self.inventory_ui.refresh_currency()
        bm = self.profile.emergence.black_market
        bm.pay_fee(self.time_of_day)
        bm.purse.add(fee)
        _, _gw_line = self.profile.emergence.factions.adjust("greenwood", 3, reason="visited the Greenwood Fence")
        if _gw_line:
            self.world_history.record(_gw_line, category="world", importance=2)
        self.persist()
        self._open_fence_trade()

    def _refuse_fence_fee(self) -> None:
        self.mmo.push_dialogue(FENCE_NAME, "Hollow Tree Fortress", "Wise. Nobody saw you, and nobody saw us.", rgb=(226, 214, 168))

    def _open_fence_trade(self) -> None:
        bm = self.profile.emergence.black_market
        stop = str(getattr(self.world_data, "jester_stop_label", "") or "")
        self.mmo.push_dialogue(FENCE_NAME, "Hollow Tree Fortress", bm.remark(stop_label=stop), rgb=(226, 214, 168))
        session = FenceTradeSession(
            bm,
            self.profile.inventory,
            self.profile.currency,
            factions=self.profile.emergence.factions,
        )
        self._present_trade_session(session)

    def _refuse_forestman_toll(self) -> None:
        if self.combat.has_weapon_equipped and not self.combat.weapon_drawn:
            self.combat.toggle_sheath()
        demander = None
        if self._toll_demander_id is not None:
            for m in self.world_data.monsters:
                if m.alive and m.id == self._toll_demander_id:
                    demander = m
                    break
        if demander is None:
            nearby = [
                m
                for m in self.world_data.monsters
                if m.alive and m.species_id == "forestman" and math.hypot(m.x - self.player.x, m.z - self.player.z) <= 16.0
            ]
            if nearby:
                demander = min(nearby, key=lambda m: math.hypot(m.x - self.player.x, m.z - self.player.z))
        self._toll_demander_id = None

        rallied: list = []
        if demander is not None:
            demander.engaged = True
            rallied = evaluate_monster_reactions(
                trigger="engaged_in_combat",
                subject=demander,
                monsters=self.world_data.monsters,
                rules=self.combat.reaction_rules,
                biome_id="dark_forest",
            )
        if rallied:
            self.mmo.push_combat(
                "You refused the Toll of the Greenwood — the Forestman sounds a horn and nearby allies join the fray!",
                rgb=(255, 168, 106),
            )
            self.set_toast("Nearby Forestmen rally into the fray!", 3.0)
        else:
            self.mmo.push_combat("You refused the Toll of the Greenwood — the Forestman draws steel!", rgb=(255, 168, 106))
            self.set_toast("Forestman turns hostile!", 2.8)

    def start_tavern_bar(self) -> None:
        """Sit down at the closest barstool in first-person view facing Bramwell and the bar."""
        if (
            self.current_zone != "tavern"
            or self.tavern_bar.is_active
            or self.tavern_dice.is_active
            or self._is_tavern_cards_active()
            or self.tavern_darts.is_active
        ):
            return
        _stool_x, seat_z = self.tavern_data.closest_bar_seat(self.player.x, self.player.z)
        self.tavern_bar.sit(seat_z)
        if self.tavern_bar_vis is not None:
            self.tavern_bar_vis.set_active(True, seat_z=seat_z)
        self.player.set_visible(False)
        self.combat_vis.set_sword_visible(False)
        self.toast_until = 0.0
        self.banner_bg.enabled = False
        self.banner_text.enabled = False
        inn = self.tavern_data.serve_bar_seat(
            seat_z, self.elapsed, line="Make yourself comfortable! Fancy a glass of pine cider?"
        )
        if inn is not None:
            self.mmo.push_dialogue(inn.name, "Tavern", inn.chat_text, rgb=(255, 228, 152))

    def stop_tavern_bar(self) -> None:
        """Stand up from the barstool and restore normal tavern exploration."""
        if not self.tavern_bar.is_active:
            return
        self.tavern_bar.stand()
        if self.tavern_bar_vis is not None:
            self.tavern_bar_vis.set_active(False)
        self.player.set_visible(True)
        self.cam_rig.snap_to(self.player, yaw_deg=self.cam_rig.yaw_deg, frame_room=False)
        self.set_toast("Stood up from the bar.", 1.8)

    def start_tavern_dice(self, opponent=None) -> None:
        """Sit down at the Tavern Dice Table in first-person view for a tabletop match."""
        if self.current_zone != "tavern" or self.tavern_dice.is_active:
            return
        opp = opponent if opponent is not None else self.tavern_data.pick_dice_opponent(self.player.x, self.player.z)
        from world.tavern_dice_visuals import OPPONENT_SEAT_POS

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
        self.player.set_visible(True)
        self.cam_rig.snap_to(self.player, yaw_deg=self.cam_rig.yaw_deg, frame_room=False)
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
        self.player.set_visible(True)
        self.cam_rig.snap_to(self.player, yaw_deg=-90.0, frame_room=False)
        self.set_toast("Stepped away from the Darts Corridor.", 1.8)

    def _sync_inn_stations(self) -> None:
        """Keep the backyard inn-station props, colliders, and exterior tournament banner synced."""
        unlocked = self.profile.emergence.inn_stations.unlocked
        self.world_data.set_inn_stations(unlocked)
        self.world_scene.sync_inn_stations(unlocked)
        tourney = self.profile.emergence.card_tournament
        self.world_scene.sync_card_tournament_banner(tourney.phase in ("registering", "active", "cooldown"))

    def _sync_frontier_outposts(self) -> None:
        """Keep the 6 roadside frontier outposts' 3D architecture and colliders in sync."""
        fo = self.profile.emergence.frontier_outposts
        snap = fo.visual_snapshot()
        self.world_data.set_frontier_outposts(snap)
        self.world_scene.sync_frontier_outposts(snap)
        self.world_data.set_host_strongholds(fo.host.visual_snapshot())
        self._sync_castle_growth()

    def _castle_banner_rgb(self, guild_id: str) -> tuple[int, int, int]:
        from core.guilds import GUILD_BY_ID

        return tuple(GUILD_BY_ID[guild_id].rgb) if guild_id in GUILD_BY_ID else (196, 168, 112)

    def _sync_castle_growth(self) -> None:
        """Show what the forts have added to the outside of Crownwatch Castle (`core/crown_seat.py`)."""
        fo = self.profile.emergence.frontier_outposts
        wings, walls, raising, friends, beacon, _shut, siege = fo.crown.visual_key(fo)
        player = getattr(self, "player", None)               # not there yet on the first call
        outside = player is not None and self.current_zone == "overworld"
        if outside and walls < 1 and self.world_data.on_castle_terrace(player.x, player.z, player.y):
            walls = 1                                        # never pull the terrace down from under the player
        growth = (walls, raising, tuple((sid, self._castle_banner_rgb(guild)) for sid, guild, _here in friends), beacon, siege)
        inside = outside and in_garden_footprint(player.x, player.z, *CASTLE_EXTERIOR_CENTER)
        # never shut the garden on a player who is standing in it
        garden_open = dict(wings)["garden"] in ("working", "dark") or (inside and self.world_data.royal_garden_open)
        self.world_data.set_castle(growth, garden_open)
        self.world_scene.castle_growth.sync(growth)

    def _apply_castle_seat(self) -> None:
        """Furnish the castle's interior for the wings and envoys of this hour. Runs right before its scene is built."""
        from core.crown_seat import site_name

        fo = self.profile.emergence.frontier_outposts
        wings, walls, _raising, friends, _beacon, shut, _siege = fo.crown.visual_key(fo)
        envoys = {sid: (site_name(sid), self._castle_banner_rgb(guild)) for sid, guild, here in friends if here}
        self.castle_data.apply_seat(dict(wings), envoys, shut, terrace=walls >= 1)

    def _handle_frontier_outpost_prop(self, site_id: str) -> None:
        """Handle `[F]` on a Frontier Outpost charter post: sabotage a hostile camp, or open the Fort Command window
        (charter, treasury, garrison, bolster, hearth rest) at a friendly one."""
        from core.frontier_outposts_site import HOSTILE_OUTPOST_STAGES, OUTPOST_SITE_BY_ID

        fo = self.profile.emergence.frontier_outposts
        site = OUTPOST_SITE_BY_ID.get(str(site_id))
        ost = fo.states.get(str(site_id))
        if site is None or ost is None:
            return

        if fo.can_command(site.site_id):
            self._open_raid_command(site.site_id)
            return
        if ost.skirmish is not None:
            self.set_toast(f"{fo.status_banner_text(site.site_id)} — jump in to help tip the battle!", 3.8)
            return

        if ost.stage in HOSTILE_OUTPOST_STAGES:
            report = fo.scout(site.site_id)
            if fo.can_sabotage(site.site_id):
                from core.frontier_outposts import SABOTAGE_STANDING, SABOTAGE_XP

                tgt_lbl = "Shaman Altar" if ost.tier >= 4 else "Beast Pen"

                def _do_sabotage() -> None:
                    ok, msg, c_line = fo.sabotage_outpost(site.site_id)
                    if not ok:
                        self.set_toast(msg, 3.6)
                        return
                    self._interaction_frame_cache = None
                    _, fac_line = self.profile.emergence.factions.adjust(
                        "crownwatch", SABOTAGE_STANDING, reason=f"sabotaged {site.name}"
                    )
                    self._award_experience(SABOTAGE_XP, persist=False)
                    if c_line:
                        self.world_history.record(c_line, category="world", importance=2)
                        self.profile.emergence.rumors.post(c_line, origin_biome=site.primary_biome)
                    if fac_line:
                        self.world_history.record(fac_line, category="world", importance=1)
                    self._sync_frontier_outposts()
                    self.persist()
                    self.set_toast(msg, 4.0)

                self._confirm_side_job(
                    f"Sabotage {site.name}",
                    f"{fo.status_banner_text(site.site_id)}.\n\n"
                    + (f"{report}\n\n" if report else "")
                    + f"Sabotage the enemy {tgt_lbl} to strip their garrison aura and weaken defenders "
                    f"(+{SABOTAGE_XP} XP)?",
                    _do_sabotage,
                )
                return
            if fo.can_wreck(site.site_id):
                from core.fort_works import WRECK_XP

                def _do_wreck() -> None:
                    ok, msg = fo.wreck_works(site.site_id)
                    if ok:
                        self._interaction_frame_cache = None
                        self._award_experience(WRECK_XP, persist=False)
                        self.world_history.record(msg, category="world", importance=1)
                        self._sync_frontier_outposts()
                        self.persist()
                    self.set_toast(msg, 3.8)

                self._confirm_side_job(
                    f"Wreck the Building Site at {site.name}",
                    f"{report}\n\nPull the building site apart (+{WRECK_XP} XP)? The raiders will start over.",
                    _do_wreck,
                )
                return
            self.set_toast(f"{fo.status_banner_text(site.site_id)} — defeat the occupying raiders to reclaim it!", 3.8)
            return

        self._open_fort_command(site.site_id)

    # --- Warden's Charter fort window (`core/fort_garrison.py`, `ui/fort_command_ui.py`) ----------------------
    def _fort_day_stamp(self) -> int:
        cal = self.world_history.calendar
        return int(cal.year) * 100 + int(cal.day)

    def _open_fort_command(self, site_id: str) -> None:
        view = self._build_fort_view(site_id)
        if view is None:
            return
        self.fort_command_ui.open(view)

    def _open_war_table(self, site_id: str) -> None:
        """No-stakes practice battle for this fort's garrison (`core/war_table.py`); nothing is written back."""
        from core.war_table import practice_battle

        fo = self.profile.emergence.frontier_outposts
        ost = fo.states.get(str(site_id))
        if ost is None:
            return
        hold = fo.holdings.get(site_id)
        troops = dict(hold.troops) if hold is not None else {}
        veterancies = {u: hold.veterancies(u) for u in hold.troops} if hold is not None else {}
        spz = hold.specialization if hold is not None else ""
        tier = int(ost.tier)

        def _new_battle(difficulty: str):
            self._war_table_serial += 1
            serial = self._fort_day_stamp() * 100 + self._war_table_serial
            return practice_battle(
                site_id, tier=tier, troops=troops, difficulty=difficulty, serial=serial,
                veterancies=veterancies, specialization=spz,
                tower_level=int(hold.tower_level) if hold is not None else 0,
                fort_works=tuple(hold.works) if hold is not None else (),
            )

        self._war_table_site, self._raid_site = str(site_id), ""
        self.fort_command_ui.close()
        self.war_table_ui.open(_new_battle)

    def _on_war_table_closed(self) -> None:
        """Back to the Fort Command window the practice battle was opened from (a raid leaves you at the gate)."""
        if self._war_table_site:
            self._open_fort_command(self._war_table_site)

    def _open_raid_command(self, site_id: str) -> None:
        """Offer command of the raid on the player's chartered fort (`FrontierOutpostsSim.begin_command`)."""
        from ui.war_table_ui import RaidSetup

        if self.war_table_ui.is_open:
            return
        em = self.profile.emergence
        fo = em.frontier_outposts
        ost, hold = fo.states[site_id], fo.holdings.get(site_id)
        sk = ost.skirmish
        sess = self._outpost_skirmishes.get(site_id)
        conditions = fo.raid_conditions(
            site_id, hour=self.time_of_day, weather_fronts=em.weather_fronts, ecology=em.ecology,
            blood_moon_active=bool(em.blood_moon.active),
        )
        battle = fo.raid_battle(site_id, conditions, **self._skirmish_carry_over(sk, sess))
        refuges = fo.refuge_names(site_id)
        ours = [u for u in battle.units if u.side == "garrison"]
        hired = sum(u.source == "troop" for u in ours)
        stakes = [
            f"Your side: {hired} of your regiments, {len(ours) - hired} explorers and volunteers.",
            f"Raiders: {len(battle.units) - len(ours)} regiments."
            + (f" {', '.join(label for label, _add in conditions)}." if conditions else ""),
            "Win: the fort stands. Wounded regiments refit from the treasury.",
            f"Lose: the charter, {format_copper(hold.treasury)} and all {hold.total_troops} hired regiments are gone.",
            f"Retreat: the fort falls, survivors reach {refuges[0]}." if refuges
            else "Retreat: no other fort of yours has room for the survivors.",
            "Losses so far in the fighting are carried over." if sess is not None
            else "Once you take command, the result stands.",
        ]

        def _begin() -> bool:
            if not fo.begin_command(site_id, battle):
                return False
            self._teardown_skirmish_session(site_id, send_home=True)
            self.persist()
            return True

        def _dismiss() -> None:
            self._raid_site = ""
            if ost.skirmish is not None and site_id not in self._outpost_skirmishes:
                ost.skirmish.live_active = False

        sk.live_active = True  # the off-screen countdown waits while the player decides
        self._war_table_site, self._raid_site = "", site_id
        self.war_table_ui.open_raid(RaidSetup(
            battle, stakes, begin=_begin, settle=lambda: self._settle_raid(site_id), checkpoint=self.persist,
            dismiss=_dismiss, refuge=refuges[0] if refuges else "",
        ))

    @staticmethod
    def _skirmish_carry_over(sk, sess) -> dict:
        """Losses of a 3D skirmish already under way, as `FrontierOutpostsSim.raid_battle` keywords."""
        from core.fort_garrison import FULL_STRENGTH

        if sess is None:
            return {}

        def _left(c) -> int:
            return max(1, min(FULL_STRENGTH, math.ceil(FULL_STRENGTH * max(0, c.hp) / max(1, c.max_hp))))

        by_handle = {c.handle: _left(c) for c in sess.combatants if not c.unit_id}
        troops: dict[str, list[int]] = {}
        for c in sess.combatants:
            if c.unit_id:
                troops.setdefault(c.unit_id, []).append(_left(c))
        ref_hp = sum(r.max_hp for r in sess.raiders) / max(1, len(sess.raiders))
        unspawned = sum(len(w) for w in getattr(sess, "pending_waves", ()))
        hp_now = sum(max(0, r.hp) for r in sess.live_raiders()) + unspawned * ref_hp
        hp_total = sum(r.max_hp for r in sess.raiders) + unspawned * ref_hp
        return {
            "raiders_left": hp_now / max(1.0, hp_total),
            "explorer_strengths": tuple(by_handle.get(h, FULL_STRENGTH) for h in sk.explorer_handles),
            "troop_strengths": troops,
        }

    def _settle_raid(self, site_id: str) -> list[str]:
        """Apply a commanded raid or Grand Siege's result and pay rewards. Returns lines for the result screen."""
        from core.frontier_outposts import GRAND_SIEGE_BOUNTY
        from core.frontier_outposts_site import OUTPOST_SITE_BY_ID

        em = self.profile.emergence
        site, ost = OUTPOST_SITE_BY_ID[site_id], em.frontier_outposts.states[site_id]
        report = em.frontier_outposts.settle_command(site_id, em.guilds)
        self._raid_site = ""
        if report is None:
            return []
        self.world_history.record(report.line, category="world", importance=report.importance)
        em.rumors.post(report.line, origin_biome=site.primary_biome)
        self._reward_fort_battle(site, ost, won=report.won, player_helped=True, razed=False)
        if report.grand_siege_won:
            b_cop, b_xp, b_stand = GRAND_SIEGE_BOUNTY
            self.profile.currency.add(b_cop)
            self.profile.add_xp(b_xp)
            em.factions.adjust("crownwatch", b_stand, reason=f"broke Grand Siege at {site.name}")
            self.inventory_ui.refresh_currency()
            self.set_toast(f"Grand Siege broken! +{format_copper(b_cop)} · +{b_xp} XP · Marshal's Commission!", 5.0)
        self._interaction_frame_cache = None
        self._sync_frontier_outposts()
        self.persist()
        return list(report.notes)

    def _open_assault_command(self, origin_site_id: str, target_site_id: str) -> None:
        """Launch an offensive War Table siege from a chartered T5 Citadel against an adjacent Monster stronghold."""
        from core.frontier_outposts import war_spoils_bounty
        from core.frontier_outposts_site import OUTPOST_SITE_BY_ID
        from ui.war_table_ui import RaidSetup

        if self.war_table_ui.is_open:
            return
        em = self.profile.emergence
        fo = em.frontier_outposts
        battle = fo.build_assault_battle(origin_site_id, target_site_id)
        if battle is None:
            self._refresh_fort_command("Cannot launch assault right now.")
            return
        origin = OUTPOST_SITE_BY_ID[origin_site_id]
        target = OUTPOST_SITE_BY_ID[target_site_id]
        tst = fo.states[target_site_id]
        ours = [u for u in battle.units if u.side == "garrison"]
        foes = [u for u in battle.units if u.side == "raiders"]
        b_cop, b_xp, _s = war_spoils_bounty(tst.tier, dread_hegemony=fo.dread_hegemony_active())
        stakes = [
            f"Campaign: {origin.name} column ({len(ours)} regiments) storming {target.name} (T{tst.tier}).",
            f"Defenders: {len(foes)} regiments behind Tier {tst.tier} barricades"
            + (" (Shaman Altar active!)." if battle.altar_aura else "."),
            f"Win: raze {target.name} (spoils {format_copper(b_cop)}, +{b_xp} XP) and earn regiment veterancy.",
            f"Lose: your column falls back wounded, but {origin.name} itself is NOT lost.",
        ]

        def _settle() -> list[str]:
            report = fo.settle_assault(origin_site_id, target_site_id, battle, em.guilds)
            self._raid_site = ""
            if report is None:
                return []
            self.world_history.record(report.line, category="world", importance=report.importance)
            em.rumors.post(report.line, origin_biome=target.primary_biome)
            if report.won and report.razed_tier >= 2:
                c, xp, stand = war_spoils_bounty(report.razed_tier, dread_hegemony=report.dread_hegemony)
                self.profile.currency.add(c)
                self.profile.add_xp(xp)
                em.factions.adjust("crownwatch", stand, reason=f"stormed {target.name}")
                self.inventory_ui.refresh_currency()
            self._interaction_frame_cache = None
            self._sync_frontier_outposts()
            self.persist()
            return list(report.notes)

        self._war_table_site, self._raid_site = str(origin_site_id), str(origin_site_id)
        self.fort_command_ui.close()
        self.war_table_ui.open_raid(RaidSetup(
            battle, stakes, begin=lambda: True, settle=_settle, checkpoint=self.persist, dismiss=lambda: None,
            refuge=origin.name,
        ))

    def _refresh_fort_command(self, message: str | None = None) -> None:
        if not self.fort_command_ui.is_open:
            return
        view = self._build_fort_view(self.fort_command_ui.site_id)
        if view is None:
            self.fort_command_ui.close()
            return
        self.fort_command_ui.refresh(view)
        if message is not None:
            self.fort_command_ui.set_message(message)

    def _build_fort_view(self, site_id: str) -> dict | None:
        """Plain view model for `FortCommandUI` (all rules stay in `FrontierOutpostsSim` / `FortHoldings`)."""
        from core.fort_garrison import (
            CHARTER_MIN_CONTRIB, CITADEL_SPEC_BY_ID, CITADEL_SPECS, TOWER_UPGRADES, TROOP_SPECS,
            WORKER_HOURS_PER_GOOD, WORKER_LOAD_QTY, WORKER_SPECS, barracks_capacity, rich_good, worker_capacity,
        )
        from core.fort_works import GREAT_SPECS, WORK_SPECS, cost_label, plots_for_tier, work_cost, work_name
        from core.supply_wagons import stop_name
        from core.frontier_outposts_site import FRIENDLY_OUTPOST_STAGES, OUTPOST_SITE_BY_ID, outpost_tier_title

        fo = self.profile.emergence.frontier_outposts
        site = OUTPOST_SITE_BY_ID.get(str(site_id))
        ost = fo.states.get(str(site_id))
        if site is None or ost is None:
            return None
        status = fo.charter_status(site.site_id)
        can_ch, why = fo.can_charter(site.site_id)
        hold = fo.holdings.get(site.site_id)
        units = []
        for spec in TROOP_SPECS:
            ok_hire, why_hire = fo.holdings.hire_check(site.site_id, spec.unit_id, ost.tier)
            ranks = hold.vet_ranks(spec.unit_id) if hold is not None else []
            units.append({
                "unit_id": spec.unit_id,
                "name": spec.name,
                "count": hold.count(spec.unit_id) if hold is not None else 0,
                "strength": sum(hold.strengths(spec.unit_id)) if hold is not None else 0,
                "max_vet": max(ranks) if ranks else 0,
                "hire": spec.hire_copper,
                "wage": spec.wage_copper,
                "min_tier": spec.min_tier,
                "locked": ost.tier < spec.min_tier,
                "can_hire": ok_hire,
                "hire_reason": why_hire,
                "max_count": spec.max_count,
                "blurb": spec.blurb,
            })
        workers = []
        local_good = rich_good(site.primary_biome)
        for wspec in WORKER_SPECS:
            ok_hire, why_hire = fo.holdings.worker_hire_check(site.site_id, wspec.unit_id, ost.tier)
            workers.append({
                "unit_id": wspec.unit_id,
                "name": wspec.name,
                "count": hold.worker_count(wspec.unit_id) if hold is not None else 0,
                "hire": hold.worker_hire_cost(wspec.unit_id) if hold is not None else wspec.hire_copper,
                "wage": wspec.wage_copper,
                "min_tier": wspec.min_tier,
                "locked": ost.tier < wspec.min_tier,
                "can_hire": ok_hire,
                "hire_reason": why_hire,
                "note": "Plentiful here: +25%" if wspec.good == local_good else "",
            })
        crew_info = [
            f"Each worker gathers one good about every {int(WORKER_HOURS_PER_GOOD)}h. Every {WORKER_LOAD_QTY} goods go "
            "into the fort as a supply load that speeds up its next tier.",
            "The crew also raises buildings: see Works. More workers build faster, but each one costs more to hire and all "
            "of them draw weekly wages.",
        ]
        works: dict[str, list[dict]] = {"works": [], "defenses": [], "great": []}
        # Treasury-funded tower fortification tiers first on the Towers tab
        cur_tl = int(hold.tower_level) if hold is not None else 0
        for tspec in TOWER_UPGRADES:
            t_state = "built" if cur_tl >= tspec.level else "open"
            ok_up, _why_up = fo.holdings.upgrade_tower_check(site.site_id, tspec.level, ost.tier)
            works["defenses"].append({
                "unit_id": tspec.upgrade_id, "name": tspec.name, "state": t_state, "min_tier": tspec.min_tier,
                "cost": format_copper(tspec.fee_copper), "locked": ost.tier < tspec.min_tier and t_state == "open",
                "blurb": tspec.blurb, "percent": 100 if t_state == "built" else 0,
                "can_queue": ok_up, "is_upgrade": True,
            })
        for tab, specs in (("works", [w for w in WORK_SPECS if not w.defense]),
                           ("defenses", [w for w in WORK_SPECS if w.defense]),
                           ("great", GREAT_SPECS)):
            for w in specs:
                wid = w.work_id
                state = "open"
                if hold is not None and wid in hold.works:
                    state = "built"
                elif hold is not None and wid in hold.queue:
                    state = "building" if wid == hold.project else "queued"
                ok_q, _why = fo.holdings.work_check(site.site_id, wid, ost.tier)
                cost = cost_label(hold.cost_of(wid) if hold is not None else work_cost(wid))
                salvaged = hold is not None and state == "open" and wid in hold.salvage
                works[tab].append({
                    "unit_id": wid, "name": work_name(wid, local_good), "state": state, "min_tier": w.min_tier,
                    "cost": f"Rebuild: {cost}" if salvaged else cost, "locked": ost.tier < w.min_tier and state == "open",
                    "blurb": w.blurb,
                    "percent": int(hold.work_progress(wid) * 100) if hold is not None else 0, "can_queue": ok_q,
                })
        ambush_drop = int(round((1.0 - fo.holdings.tower_ambush_multiplier(site.site_id)) * 100)) if hold is not None else 0
        relief_h = fo.holdings.raid_relief(site.site_id) if hold is not None else 0.0
        ranged_n = hold.ranged_count if hold is not None else 0
        defense_info = [
            f"Tower upgrades are funded from the fort treasury (no plot needed); Bastions are built by workers on fort plots. "
            f"Hired Crossbowmen & Ballista Crews ({ranged_n} here) man the elevated tower perches in live skirmishes.",
            f"Active suppression: -{ambush_drop}% nearby road ambushes · -{relief_h:.1f}/h raid pressure · "
            f"+{int(round(fo.holdings.defense_bonus(site.site_id, tier=ost.tier) * 100))}% off-screen defense.",
        ]
        great_info = [
            "A Great Work takes one fort's crew about two weeks, and it serves every fort you hold. Each fort can raise one, "
            "and no two forts can raise the same one.",
            "Supply lines help: point your other forts' wagons here (Works, Supply line) and their goods go straight to the "
            "building site.",
        ]
        orders = {}
        if hold is not None:
            orders = {
                "split": f"Goods: {hold.split}% works, {100 - hold.split}% {'wagons' if hold.line else 'fort'}",
                "foreman": f"Foreman picks: {'on' if hold.foreman else 'off'}",
                "line": f"Supply line: {stop_name(hold.line) if hold.line else 'none'}",
            }
        if hold is not None and hold.total_workers > 0:
            stored = sum(hold.stores.values())
            if ost.skirmish is not None:
                crew_info.append("The crew is sheltering from the raid.")
            elif ost.tier < 5:
                crew_info.append(f"Building speed: x{1.0 + hold.worker_build_rate(site.primary_biome):.1f}   ·   "
                                 f"In store: {stored:.1f} goods")
            else:
                crew_info.append(f"The Citadel is complete: supply loads now keep it secure.   ·   In store: {stored:.1f} goods")
        friendly = ost.stage in FRIENDLY_OUTPOST_STAGES and ost.skirmish is None
        can_bolster = friendly and fo.can_bolster(site.site_id)
        nxt = f" -> T{ost.tier + 1}" if ost.tier < 5 else ""
        title = outpost_tier_title(ost.stage, ost.tier, site.primary_biome)
        spz_id = str(status.get("specialization", ""))
        spz_tag = f" · {CITADEL_SPEC_BY_ID[spz_id].name}" if spz_id in CITADEL_SPEC_BY_ID else ""
        corr_n = len(status.get("corridor_neighbors") or ())
        corr_tag = f" · {corr_n} T5 Link{'s' if corr_n != 1 else ''}" if corr_n else ""
        can_spec = bool(status["chartered"] and friendly and ost.tier >= 5 and not spz_id)
        spec_idx = int(getattr(self, "_fort_spec_idx", 0)) % len(CITADEL_SPECS)
        chosen_spec = CITADEL_SPECS[spec_idx]
        spec_label = f"Build {chosen_spec.name} ({format_copper(chosen_spec.fee_copper)})"
        campaign_label = ""
        relief_tgts = list(status.get("relief_targets") or ())
        assault_tgts = list(status.get("assault_targets") or ())
        if relief_tgts:
            campaign_label = f"Relief -> {OUTPOST_SITE_BY_ID[relief_tgts[0]].name}"
        elif assault_tgts:
            campaign_label = f"Assault {OUTPOST_SITE_BY_ID[assault_tgts[0]].name}"
        if not can_ch and not status["chartered"] and ost.player_contrib < CHARTER_MIN_CONTRIB and not why:
            why = "Support this fort first."
        return {
            "site_id": site.site_id,
            "title": f"{site.name} — T{ost.tier} {title}{spz_tag}",
            "status": fo.status_banner_text(site.site_id) + corr_tag,
            "tier": int(ost.tier),
            "chartered": bool(status["chartered"]),
            "can_charter": bool(can_ch),
            "charter_reason": why,
            "charter_fee": int(status["fee"]),
            "purse": int(self.profile.currency.total_copper),
            "treasury": int(status["treasury"]),
            "wage_bill": int(status["wage_bill"]),
            "payday_hours": int(status["payday_hours"]),
            "toll_per_day": int(status["toll_per_day"]),
            "withdrawable": int(status["withdrawable"]),
            "capacity": barracks_capacity(ost.tier),
            "troop_total": int(status["troops"]),
            "player_contrib": float(status["player_contrib"]),
            "can_bolster": bool(can_bolster),
            "bolster_label": f"Bolster T{ost.tier}{nxt}",
            "can_rest": bool(friendly and fo.can_claim_rest(site.site_id, self._fort_day_stamp())),
            "can_specialize": can_spec,
            "spec_label": spec_label,
            "campaign_label": campaign_label,
            "log": list(status["log"]),
            "units": units,
            "workers": workers,
            "worker_total": int(status["workers"]),
            "worker_capacity": hold.worker_room(ost.tier) if hold is not None else worker_capacity(ost.tier),
            "crew_info": crew_info,
            "works": works["works"],
            "defenses": works["defenses"],
            "defense_info": defense_info,
            "tower_level": cur_tl,
            "great": works["great"],
            "great_info": great_info,
            "plots_used": hold.plots_used() if hold is not None else 0,
            "plots_total": plots_for_tier(ost.tier),
            "orders": orders,
        }

    def _on_fort_action(self, kind: str, arg: str) -> None:
        """Buttons in the Fort Command window."""
        from core.fort_garrison import CITADEL_SPECS

        fo = self.profile.emergence.frontier_outposts
        sid = self.fort_command_ui.site_id
        cur = self.profile.currency
        msg = ""
        if kind == "charter":
            ok, msg, c_line = fo.buy_charter(sid, cur)
            if ok and c_line:
                self.world_history.record(c_line, category="world", importance=2)
            if ok:
                from core.frontier_outposts_site import OUTPOST_SITE_BY_ID

                _site = OUTPOST_SITE_BY_ID.get(sid)
                self._note_mail_deed(
                    "fort_charter",
                    _site.name if _site is not None else sid,
                    _site.primary_biome if _site is not None else "valley",
                )
        elif kind == "hire":
            ok, msg = fo.hire_troop(sid, arg)
        elif kind == "dismiss":
            ok, msg = fo.holdings.dismiss(sid, arg)
        elif kind == "hire_worker":
            ok, msg = fo.hire_worker(sid, arg)
        elif kind == "dismiss_worker":
            ok, msg = fo.holdings.dismiss_worker(sid, arg)
        elif kind == "queue_work":
            ok, msg = fo.queue_work(sid, arg)
        elif kind == "upgrade_tower":
            ok, msg = fo.upgrade_tower(sid, int(arg) if str(arg).isdigit() else 0)
        elif kind == "cancel_work":
            ok, msg = fo.holdings.cancel_work(sid, arg, rich=fo.rich_good_at(sid))
        elif kind == "demolish_work":
            ok, msg = fo.holdings.demolish_work(sid, arg, rich=fo.rich_good_at(sid))
        elif kind == "split":
            ok, msg = fo.holdings.cycle_split(sid)
        elif kind == "foreman":
            ok, msg = fo.holdings.toggle_foreman(sid)
        elif kind == "line":
            ok, msg = fo.cycle_line(sid)
        elif kind == "deposit":
            ok, msg = fo.holdings.deposit(sid, int(arg) if arg.isdigit() else cur.total_copper, cur)
        elif kind == "withdraw":
            ok, msg = fo.holdings.withdraw(sid, fo.holdings.withdrawable(sid), cur)
        elif kind == "next_spec":
            self._fort_spec_idx = (int(getattr(self, "_fort_spec_idx", 0)) + 1) % len(CITADEL_SPECS)
            sp = CITADEL_SPECS[self._fort_spec_idx]
            self._refresh_fort_command(f"{sp.name}: {sp.blurb}")
            return
        elif kind == "specialize":
            sp = CITADEL_SPECS[int(getattr(self, "_fort_spec_idx", 0)) % len(CITADEL_SPECS)]
            ok, msg = fo.dedicate_citadel(sid, sp.spec_id)
        elif kind == "campaign":
            relief_tgts = fo.relief_targets(sid)
            assault_tgts = fo.assault_targets(sid)
            if relief_tgts:
                _ok, msg = fo.send_relief(sid, relief_tgts[0])
            elif assault_tgts:
                self._open_assault_command(sid, assault_tgts[0])
                return
            else:
                msg = "No campaign target available."
        elif kind == "bolster":
            self._fort_bolster(sid)
            self._refresh_fort_command()
            return
        elif kind == "rest":
            self._fort_rest(sid)
            self._refresh_fort_command()
            return
        elif kind == "war_table":
            self._open_war_table(sid)
            return
        else:
            return
        self._interaction_frame_cache = None
        self.inventory_ui.refresh_currency()
        self.persist()
        self._refresh_fort_command(msg)

    def _fort_rest(self, site_id: str) -> None:
        """Daily Hearth Vigor at a Thriving Frontier Post."""
        from core.frontier_outposts_site import OUTPOST_SITE_BY_ID

        fo = self.profile.emergence.frontier_outposts
        site = OUTPOST_SITE_BY_ID.get(str(site_id))
        ost = fo.states.get(str(site_id))
        if site is None or ost is None:
            return
        day_stamp = self._fort_day_stamp()
        if not fo.can_claim_rest(site.site_id, day_stamp):
            self.set_toast(f"You already rested at {site.name}'s hearth today.", 3.0)
            return
        if any(m.engaged and m.alive and not m.is_player_ally for m in self.world_data.monsters):
            self.set_toast("Cannot rest at the hearth while engaged in combat!", 3.2)
            return
        ok, msg = fo.claim_rest(site.site_id, day_stamp)
        if ok:
            from core.player_effects import ActiveSpellEffect

            self._interaction_frame_cache = None
            self.combat.hp = self.combat.max_hp
            self.profile.spellbook.restore_all()
            fx = fo.frontline_effects()
            buff_s = fx.hearth_buff_seconds + (30.0 if ost.tier >= 5 else 0.0)
            self.player_effects.apply_potion(
                ActiveSpellEffect(
                    spell_id="frontier_hearth_vigor",
                    name="Frontier Vigor",
                    effect_type="buff",
                    remaining_s=buff_s,
                    duration_s=buff_s,
                    speed_multiplier=1.12,
                    regen_tick_hp=2,
                    regen_tick_interval=5.0,
                    color_rgb=(255, 198, 92),
                    core_rgb=(255, 240, 188),
                    icon_style="green_cross",
                    caster_name=site.name,
                    is_potion=True,
                    stack_group="frontier_hearth",
                )
            )
            self.persist()
            mins = round(buff_s / 60.0, 1)
            msg = f"{msg} (+12% Speed & Regen for {mins:g}m)"
        self.set_toast(msg, 4.0)

    def _fort_bolster(self, site_id: str) -> None:
        """Deliver raw ore/herbs/timber to speed up a friendly fort's construction."""
        from core.frontier_outposts import BOLSTER_QTY, BOLSTER_STANDING, BOLSTER_XP
        from core.frontier_outposts_site import OUTPOST_SITE_BY_ID

        fo = self.profile.emergence.frontier_outposts
        site = OUTPOST_SITE_BY_ID.get(str(site_id))
        if site is None or not fo.can_bolster(site.site_id):
            return
        chosen_good, _slot_refs, counts = fo.find_bolster_supply(site.site_id, self.profile.inventory)
        if not chosen_good:
            self.set_toast(
                f"Need {BOLSTER_QTY} raw ore, wild herbs, or cut timber in your pack to bolster {site.name} "
                f"(have {counts['ore']} ore, {counts['herbs']} herbs, {counts['wood']} timber).",
                3.8,
            )
            return
        ok, msg, c_line = fo.bolster_from_inventory(site.site_id, self.profile.inventory, guilds=self.profile.emergence.guilds)
        if not ok:
            self.set_toast(msg, 3.6)
            return
        self._interaction_frame_cache = None
        _, fac_line = self.profile.emergence.factions.adjust("crownwatch", BOLSTER_STANDING, reason=f"bolstered {site.name}")
        self._award_experience(BOLSTER_XP, persist=False)
        if c_line:
            self.world_history.record(c_line, category="world", importance=2)
            self.profile.emergence.rumors.post(c_line, origin_biome=site.primary_biome)
        if fac_line:
            self.world_history.record(fac_line, category="world", importance=1)
        self._note_mail_deed("fort_reclaim", site.name, site.primary_biome)
        self._sync_frontier_outposts()
        self.inventory_ui.refresh()
        self.persist()
        self.set_toast(f"{msg} (+{BOLSTER_XP} XP)", 3.8)

    # --- Ledger of Holdings: passive income (`core/passive_holdings.py`, `ui/holdings_ledger_ui.py`) ---------
    _HOLDINGS_HOSTS: dict[str, str] = {
        "forts": "each fort's Quartermaster",
        "trade": "Captain Vane at the Merchant Faire",
        "guild": "the Crownwatch Bank",
        "bank": "the Crownwatch Bank",
        "sponsor": "the Crownwatch Bank",
        "kitchen": "Bramwell at The Pinecrest Inn",
    }

    def _open_holdings_ledger(self, tab: str, editable: tuple[str, ...]) -> None:
        self._holdings_editable = tuple(editable)
        self.holdings_ui.open(self._build_holdings_view(), tab)

    def _refresh_holdings_ledger(self, message: str | None = None) -> None:
        if not self.holdings_ui.is_open:
            return
        self.holdings_ui.refresh(self._build_holdings_view())
        if message is not None:
            self.holdings_ui.set_message(message)

    def _build_holdings_view(self) -> dict:
        """Plain view model for `HoldingsLedgerUI`."""
        from core import passive_holdings as phm
        from core.caravans import CARAVAN_ROUTES
        from core.explorer_roster import WANDERER_HANDLES
        from core.fort_garrison import barracks_capacity
        from core.frontier_outposts_site import OUTPOST_SITE_BY_ID
        from core.guilds import GUILD_SPECS

        em = self.profile.emergence
        ph = em.holdings
        fo = em.frontier_outposts
        now = float(self.world_history.calendar.total_hours)
        forts = []
        for sid in fo.holdings.forts:
            site = OUTPOST_SITE_BY_ID.get(sid)
            st = fo.states.get(sid)
            if site is None or st is None:
                continue
            s = fo.charter_status(sid)
            forts.append({
                "name": site.name, "tier": int(st.tier), "treasury": int(s["treasury"]), "wage_bill": int(s["wage_bill"]),
                "troops": int(s["troops"]), "workers": int(s["workers"]), "capacity": barracks_capacity(st.tier), "toll_per_day": int(s["toll_per_day"]),
                "payday_hours": int(s["payday_hours"]),
            })
        trade = [{
            "route_id": r.route_id, "name": r.name, "good": r.good, "shares": ph.trade_shares.get(r.route_id, 0),
            "max": phm.TRADE_SHARE_MAX_PER_ROUTE, "price": phm.TRADE_SHARE_PRICE,
            "dividend": ph.trade_dividend_per_share(r.route_id, fo, em.market),
            "ambush_pct": int(round(ph.convoy_ambush_chance(r.route_id, fo) * 100)),
            "sellback": int(phm.TRADE_SHARE_PRICE * phm.SELLBACK_FRACTION),
        } for r in CARAVAN_ROUTES]
        ranked = [spec.guild_id for spec, _st in em.guilds.ranked_guilds()]
        champ = em.guilds.active_champion_guild()
        guild = [{
            "guild_id": g.guild_id, "name": g.name,
            "rank": (ranked.index(g.guild_id) + 1) if g.guild_id in ranked else len(GUILD_SPECS),
            "stakes": ph.guild_stakes.get(g.guild_id, 0), "max": phm.GUILD_STAKE_MAX, "price": phm.GUILD_STAKE_PRICE,
            "dividend": ph.guild_dividend_per_stake(g.guild_id, em.guilds, fo), "champion": champ == g.guild_id,
            "sellback": int(phm.GUILD_STAKE_PRICE * phm.SELLBACK_FRACTION),
        } for g in GUILD_SPECS]
        rate = ph.deposit_rate(fo)
        garden, pond = self.profile.garden, self.profile.pond
        if not garden.unlocked:
            g_txt = "not rented (ask Bramwell)"
        elif garden.beds[0].empty:
            g_txt = "empty - plant a herb and the kitchen keeps it going"
        else:
            left = garden.beds[0].hours_left(now)
            g_txt = "ripe" if left <= 0 else f"ripens in {int(left) + 1}h"
        if not pond.unlocked:
            p_txt = "not rented (ask Bramwell)"
        elif pond.empty:
            p_txt = "empty - stock it with fish"
        else:
            left = pond.hours_left(now)
            p_txt = "ready" if left <= 0 else f"ready in {int(left) + 1}h"
        return {
            "purse": int(self.profile.currency.total_copper),
            "pending": dict(ph.pending),
            "total_pending": ph.total_pending(),
            "payday_hours": int(round(ph.payout_hours_left)),
            "history": list(ph.history),
            "editable_tabs": list(self._holdings_editable),
            "hosts": dict(self._HOLDINGS_HOSTS),
            "forts": forts,
            "trade": trade,
            "guild": guild,
            "bank": {
                "deposit": ph.deposit, "max": phm.DEPOSIT_MAX, "rate_pct": round(rate * 100.0, 2),
                "interest": int(ph.deposit * rate), "frontline_label": fo.frontline_effects().label,
            },
            "sponsor": {
                "active": [
                    {"handle": h, "weeks_left": max(1, int(round(rec.get("h", 0.0) / phm.PAYOUT_PERIOD_HOURS))),
                     "base": phm.sponsor_base_cut(h)}
                    for h, rec in ph.sponsorships.items()
                ],
                "candidates": [h for h in WANDERER_HANDLES if h not in ph.sponsorships],
                "fee": phm.SPONSOR_FEE, "max": phm.SPONSOR_MAX, "weeks": phm.SPONSOR_WEEKS,
            },
            "kitchen": {
                "active": ph.kitchen_active(now), "hours_left": ph.kitchen_hours_left(now), "fee": phm.KITCHEN_FEE,
                "garden": g_txt, "pond": p_txt,
            },
        }

    def _on_holdings_action(self, kind: str, arg: str) -> None:
        """Buttons in the Ledger of Holdings."""
        from core.passive_holdings import SOURCE_LABEL, SOURCES

        em = self.profile.emergence
        ph = em.holdings
        cur = self.profile.currency
        tab_of = {
            "buy_share": "trade", "sell_share": "trade", "buy_stake": "guild", "sell_stake": "guild",
            "deposit": "bank", "withdraw": "bank", "sponsor": "sponsor", "sign_kitchen": "kitchen",
        }
        if kind in tab_of and tab_of[kind] not in self._holdings_editable:
            self._refresh_holdings_ledger(f"Visit {self._HOLDINGS_HOSTS[tab_of[kind]]} to manage this.")
            return
        msg = ""
        if kind == "claim":
            srcs = SOURCES if arg in ("", "all") else ((arg,) if arg in SOURCES else ())
            got = ph.claim(cur, srcs)
            label = "all holdings" if len(srcs) > 1 else SOURCE_LABEL.get(arg, arg)
            msg = f"Collected {format_copper(got)} from {label}." if got else "Nothing to collect yet."
        elif kind == "buy_share":
            _ok, msg = ph.buy_trade_share(arg, cur)
        elif kind == "sell_share":
            _ok, msg = ph.sell_trade_share(arg, cur)
        elif kind == "buy_stake":
            _ok, msg = ph.buy_guild_stake(arg, cur)
        elif kind == "sell_stake":
            _ok, msg = ph.sell_guild_stake(arg, cur)
        elif kind == "deposit":
            _ok, msg = ph.deposit_coin(int(arg) if arg.isdigit() else cur.total_copper, cur)
        elif kind == "withdraw":
            _ok, msg = ph.withdraw_coin(int(arg) if arg.isdigit() else ph.deposit, cur)
        elif kind == "sponsor":
            _ok, msg = ph.sponsor(arg, cur, careers=em.careers, guilds=em.guilds)
        elif kind == "sign_kitchen":
            _ok, msg = ph.sign_kitchen(float(self.world_history.calendar.total_hours), cur)
        else:
            return
        self.inventory_ui.refresh_currency()
        self.persist()
        self._refresh_holdings_ledger(msg)

    # --- The throne room: wings, envoys and the castle's defence (`core/crown_seat.py`, `ui/castle_court_ui.py`) ---
    def _castle_court_view(self) -> dict:
        from core.crown_view import court_view

        em = self.profile.emergence
        return court_view(em.frontier_outposts, purse=int(self.profile.currency.total_copper), market=em.market, hour=self.time_of_day,
                          at_port=self._court_at_port, at_banner=self._court_at_banner)

    def _open_castle_court(self, tab: str = "", *, only: str = "", at_port: bool = False, at_banner: bool = False) -> None:
        """The throne room window, or just one tab of it elsewhere (`only` is then its title)."""
        self._court_at_port, self._court_at_banner = at_port, at_banner
        self.castle_court_ui.open(self._castle_court_view(), tab, only)

    def _refresh_castle_court(self, message: str | None = None) -> None:
        if not self.castle_court_ui.is_open:
            return
        self.castle_court_ui.refresh(self._castle_court_view())
        if message is not None:
            self.castle_court_ui.set_message(message)

    def _on_castle_action(self, kind: str, arg: str) -> None:
        """Buttons in the throne room window."""
        em = self.profile.emergence
        fo = em.frontier_outposts
        crown = fo.crown
        if kind == "command":
            self._open_castle_defence()
            return
        if kind == "land":
            if self._court_at_port:
                self._open_invasion_battle()
            return
        if kind == "march":
            if self._court_at_banner:
                self._open_invasion_battle(march=True)
            return
        if kind == "build":
            _ok, msg = crown.set_project(fo, arg)
        elif kind == "grant":
            _ok, msg = crown.grant(fo, arg)
        elif kind == "buy":
            _ok, msg = crown.buy_stall(fo, arg, self.profile.currency, em.market)
            self.inventory_ui.refresh_currency()
        elif kind == "admit":
            site_id, _sep, unit_id = arg.partition("|")
            _ok, msg = crown.admit(fo, site_id, unit_id)
        elif kind == "relief":
            _ok, msg = crown.send_relief(fo, arg)
        elif kind == "gift":
            _ok, msg = fo.host.invasion.give(self.profile.currency)
            self.inventory_ui.refresh_currency()
        elif kind == "fortify":
            _ok, msg = fo.host.invasion.fortify()
        elif kind == "muster":
            _ok, msg = fo.host.invasion.muster(fo, arg)
        elif kind == "recall":
            _ok, msg = fo.host.invasion.dismiss(fo, int(arg))
        else:
            return
        self._sync_frontier_outposts()
        self.persist()
        self._refresh_castle_court(msg)

    def _open_castle_defence(self) -> None:
        """Offer command of the battle at the castle gates (`CrownSeat.begin_command`)."""
        from ui.war_table_ui import RaidSetup

        fo = self.profile.emergence.frontier_outposts
        crown = fo.crown
        if self.war_table_ui.is_open or not crown.can_command():
            return
        march = crown.march
        battle = crown.build_battle(fo)
        ours = [u for u in battle.units if u.side == "garrison"]
        relief = sum(u.source == "relief" for u in ours)
        stakes = [
            f"Your side: {len(ours) - relief} regiments and explorers of the castle, {relief} from your forts.",
            f"Raiders: {len(battle.units) - len(ours)} regiments.",
            "Win: every wing stands and the raiders' stronghold is left weakened.",
            "Lose: two wings burn, the walls lose a level and a market stall shuts for days.",
            "Relief regiments go home afterwards with the strength they have left.",
            "Once you take command, the result stands.",
        ]

        def _begin() -> bool:
            if not crown.begin_command(battle):
                return False
            self.persist()
            return True

        def _dismiss() -> None:
            if march.battle is None:
                march.live = False

        march.live = True  # the raiders wait while the player decides
        self.castle_court_ui.close()
        self._war_table_site, self._raid_site = "", ""
        self.war_table_ui.open_raid(RaidSetup(
            battle, stakes, begin=_begin, settle=self._settle_castle_defence, checkpoint=self.persist, dismiss=_dismiss, castle=True,
        ))

    def _settle_castle_defence(self) -> list[str]:
        """Apply the battle the player commanded and pay for a victory. Returns lines for the result screen."""
        from core.crown_seat import SIEGE_BOUNTY

        em = self.profile.emergence
        report = em.frontier_outposts.crown.settle(em.frontier_outposts)
        if report is None:
            return []
        em.rumors.post(report.line, origin_biome="crownwatch")
        notes = list(report.notes)
        if report.won:
            copper, xp, standing = SIEGE_BOUNTY
            self.profile.currency.add(copper)
            self._award_experience(xp, persist=False)
            em.factions.adjust("crownwatch", standing, reason="held Crownwatch Castle")
            self.inventory_ui.refresh_currency()
            notes.insert(0, f"The King's reward: {format_copper(copper)} and {xp} XP.")
        self._interaction_frame_cache = None
        self._sync_frontier_outposts()
        self.persist()
        return notes

    def _update_warhost(self) -> None:
        """The vanguard of a warhost marching on the castle, met on the road. Beating it weakens the warhost."""
        import zlib

        from assets.monsters import spawn_monster
        from core import blood_moon as bm
        from core.frontier_outposts_site import OUTPOST_SITE_BY_ID, OUTPOST_SPAWN_ID_PREFIX
        from core.wagon_routes import wagon_xz

        fo = self.profile.emergence.frontier_outposts
        march = fo.crown.march
        if march is None:
            return
        if self.current_zone != "overworld" or march.at_gates or march.vanguard_beaten:
            march.held = False  # `_update_frontier_outposts` clears its raiders away
            return
        x, z, _facing = wagon_xz(self.world_data, march, march.hour_fraction(fo.hour_fraction))
        dist = math.hypot(x - self.player.x, z - self.player.z)
        monsters = self.world_data.monsters
        prefix = f"{OUTPOST_SPAWN_ID_PREFIX}wh~{march.serial}~"
        if march.held:
            if any(m.alive and not m.removed for m in monsters if m.id.startswith(prefix)):
                march.held = dist <= 110.0
                return
            line = fo.crown.beat_vanguard(fo)
            if line:
                self.world_history.record(line, category="world", importance=2)
                self.set_toast(line, 4.0)
                self.persist()
        elif dist <= 60.0:
            site = OUTPOST_SITE_BY_ID[march.origin]
            band = bm.local_level_band(monsters, x, z)
            for idx in range(6):
                ang = math.tau * idx / 6.0 + 0.4
                sx, sz = self.world_data.resolve_collisions(x + math.sin(ang) * 4.2, z + math.cos(ang) * 4.2, player_radius=0.65)
                mid = f"{prefix}{idx}"
                try:
                    rm = spawn_monster(
                        site.raider_species[idx % len(site.raider_species)], mid, sx, sz,
                        y=float(self.world_data.sample_ground(sx, sz)[0]), temperament="aggressive",
                        facing_deg=math.degrees(math.atan2(self.player.x - sx, self.player.z - sz)),
                        seed=zlib.crc32(mid.encode("utf-8")) & 0x7FFFFFFF, level=bm.pick_level(band, 0.40 + 0.10 * idx),
                    )
                except (KeyError, ValueError):
                    continue
                monsters.append(rm)
                march.held = True

    def _update_host_fleet(self, dt: float) -> None:
        """The Host's ships off Coral Cove, and the force they put ashore when the player meets it (`core/host_war.py`)."""
        import zlib

        from assets.monsters import spawn_monster
        from core import blood_moon as bm
        from core.frontier_outposts_site import OUTPOST_SPAWN_ID_PREFIX
        from core.host_strongholds import war_beasts
        from core.host_war import INTERCEPT_STANDING, WAVE_SPECIES, fleet_xz

        em = self.profile.emergence
        fo = em.frontier_outposts
        fleet = fo.host.fleet
        if self.profile.far_shore.unlocked:
            fo.host.charted = True
        if self.current_zone != "overworld":
            if fleet is not None:
                fleet.held = False  # `_update_frontier_outposts` clears its raiders away
            if self._fleet_vis is not None:
                self._fleet_vis.clear()
            return
        px, pz = self.player.x, self.player.z
        if fleet is not None and self._fleet_vis is None:
            from world.host_fleet_visuals import HostFleetVisuals

            self._fleet_vis = HostFleetVisuals(self.world_scene.root)
        if self._fleet_vis is not None:
            sailed = None
            if fleet is not None:
                done = fleet.sea_done + (fleet.hour_fraction(fo.hour_fraction) if fleet.at_sea else 0.0)
                sailed = min(1.0, done / max(0.01, fleet.sea_total))
            self._fleet_vis.sync(sailed, fleet is not None and fleet.grand, (px, pz), self.elapsed, dt)
        if fleet is None or not (fleet.held or fleet.can_intercept) or farshore.is_far(px):
            return
        monsters = self.world_data.monsters
        prefix = f"{OUTPOST_SPAWN_ID_PREFIX}hf~{fleet.serial}~{fleet.waves_beaten}~"
        x, z, _facing = fleet_xz(self.world_data, fleet, fo.hour_fraction)
        dist = math.hypot(x - px, z - pz)
        if fleet.held:
            if any(m.alive and not m.removed for m in monsters if m.id.startswith(prefix)):
                fleet.held = dist <= 110.0
                return
            lines = fo.beat_host_wave()
            for line in lines:
                self.world_history.record(line, category="world", importance=2)
            for line in lines[1:]:
                self.mmo.push_system(line, rgb=(224, 206, 156))
            if lines:
                self.set_toast(lines[0], 4.5)
            if fo.host.fleet is None:
                _, fac_line = em.factions.adjust("crownwatch", INTERCEPT_STANDING, reason="turned back a raiding force")
                if fac_line:
                    self.world_history.record(fac_line, category="world", importance=2)
            self.persist()
        elif dist <= 60.0:
            wave = WAVE_SPECIES[fleet.waves_beaten]
            if fleet.beasts and fleet.waves_beaten:
                wave = war_beasts(wave)
            band = bm.local_level_band(monsters, x, z)
            for idx, species in enumerate(wave):
                ang = math.tau * idx / len(wave) + 0.4
                sx, sz = self.world_data.resolve_collisions(x + math.sin(ang) * 3.8, z + math.cos(ang) * 3.8, player_radius=0.65)
                mid = f"{prefix}{idx}"
                try:
                    rm = spawn_monster(
                        species, mid, sx, sz, y=float(self.world_data.sample_ground(sx, sz)[0]), temperament="aggressive",
                        facing_deg=math.degrees(math.atan2(px - sx, pz - sz)),
                        seed=zlib.crc32(mid.encode("utf-8")) & 0x7FFFFFFF,
                        level=bm.pick_level(band, 0.35 + 0.10 * idx + (0.15 if fleet.grand else 0.0)),
                    )
                except (KeyError, ValueError):
                    continue
                monsters.append(rm)
                fleet.held = True

    def _keep_stronghold_monster(self, m, sid: str, epoch: str, slot: int) -> bool:
        """Count a fallen defender of one of the Host's strongholds, and say whether `m` should stay in the world."""
        holds = self.profile.emergence.frontier_outposts.host.strongholds
        st = holds.states.get(sid)
        if st is None or str(st.epoch) != epoch:
            if m.alive:
                m.removed = True
            return m.alive is False and not m.removed
        if not m.alive:
            if not getattr(m, "_fall_counted", False):
                m._fall_counted = True
                if holds.note_down(sid, slot):
                    self._stronghold_cleared(sid)
            return not m.removed
        if not m.removed and math.hypot(m.x - self.player.x, m.z - self.player.z) > 125.0:
            m.removed = True
            self._stronghold_mustered.discard((sid, st.epoch))
        return not m.removed

    def _stronghold_cleared(self, sid: str) -> None:
        """The last defender fell: a standing fort can be razed, a building crew's work is lost."""
        from core.host_strongholds import STRONGHOLD_BY_ID

        holds = self.profile.emergence.frontier_outposts.host.strongholds
        self._interaction_frame_cache = None
        line = holds.set_back(sid)
        if line:
            self.world_history.record(line, category="world", importance=2)
            self._sync_frontier_outposts()
            self.set_toast(line, 4.5)
        else:
            self.set_toast(f"The garrison of {STRONGHOLD_BY_ID[sid].site.name} is dead. Burn it from the war totem in the yard!", 5.0)
        self.persist()

    def _update_strongholds(self, dt: float) -> None:
        """The Host's strongholds while the player is on the Far Shore: models, garrisons, patrols (`core/host_strongholds.py`)."""
        import zlib

        from assets.monsters import spawn_monster
        from core.frontier_outposts_site import OUTPOST_SPAWN_ID_PREFIX
        from core.host_strongholds import STRONGHOLDS, patrol_post

        if self._landing_won and not self.war_table_ui.is_open:  # however the result screen was closed
            self._landing_won = False
            if self.current_zone == "overworld" and not farshore.is_far(self.player.x):
                self.sail("farshore")
        px, pz = self.player.x, self.player.z
        if self.current_zone != "overworld" or not farshore.is_far(px):
            self._stronghold_mustered.clear()
            self._leave_beachhead()
            return
        self._stronghold_timer -= dt
        if self._stronghold_timer > 0.0:
            return
        self._stronghold_timer = 0.5
        host = self.profile.emergence.frontier_outposts.host
        holds = host.strongholds
        snap = host.visual_snapshot()
        self.world_data.set_host_strongholds(snap)
        self.world_scene.strongholds.sync(snap)
        seen = holds.sight(px, pz)
        if seen is not None:
            host.charted = True
            line = f"You found {seen.title}. {seen.gives}"
            self.world_history.record(line, category="world", importance=2)
            self.mmo.push_system(line, rgb=(224, 206, 156))
        self._update_beachhead(px, pz)
        monsters = self.world_data.monsters
        for spec in STRONGHOLDS:
            dist = math.hypot(spec.site.x - px, spec.site.z - pz)
            if dist > 82.0:
                continue
            st = holds.states[spec.sid]
            prefix = f"{OUTPOST_SPAWN_ID_PREFIX}hs~{spec.sid}~{st.epoch}~"
            here = {m.id: m for m in monsters if m.id.startswith(prefix)}
            # Nobody appears in front of the player: the gaps in a garrison that was already out fill only from afar
            if (spec.sid, st.epoch) not in self._stronghold_mustered or dist > 45.0:
                self._stronghold_mustered.add((spec.sid, st.epoch))
                for slot, species, (x, z), level in holds.roster(spec.sid):
                    mid = f"{prefix}{slot}"
                    if mid in here:
                        continue
                    sx, sz = self.world_data.resolve_collisions(x, z, player_radius=0.65)
                    m = spawn_monster(
                        species, mid, sx, sz, y=float(self.world_data.sample_ground(sx, sz)[0]), temperament="aggressive",
                        facing_deg=spec.site.rot_deg + 180.0, seed=zlib.crc32(mid.encode("utf-8")) & 0x7FFFFFFF, level=level,
                    )
                    monsters.append(m)
                    here[mid] = m
            if st.status not in ("standing", "sabotaged"):
                continue
            for slot in (6, 7):                      # the patrols walk the walls
                m = here.get(f"{prefix}{slot}")
                if m is None or not m.alive or m.engaged:
                    continue
                step = getattr(m, "_patrol_step", 0)
                if math.hypot(m.x - m.home_x, m.z - m.home_z) < 1.6:
                    m._patrol_step = step = step + 1
                    m.home_x, m.home_z = patrol_post(spec, slot, step)
                m._wander_x, m._wander_z = m.home_x, m.home_z

    # --- The Crown's beachhead (`core/crown_invasion.py`) ---
    def _leave_beachhead(self) -> None:
        attack = self.profile.emergence.frontier_outposts.host.invasion.attack
        if attack is not None:
            attack.held = False  # `_update_frontier_outposts` clears its vanguard away
        if self._beachhead_guard:
            self._beachhead_guard = ()
            self.mmo.release_outpost_troops("beachhead")

    def _update_beachhead(self, px: float, pz: float) -> None:
        """The regiments on guard, and the vanguard of an attack when the player goes out to meet it."""
        import zlib

        from assets.monsters import spawn_monster
        from core.crown_invasion import BEACHHEAD, BEACHHEAD_ID, POSTS, VANGUARD, VANGUARD_LEVEL, VANGUARD_LOCAL
        from core.frontier_outposts_site import OUTPOST_SPAWN_ID_PREFIX, local_to_world

        iv = self.profile.emergence.frontier_outposts.host.invasion
        near = iv.held and math.hypot(BEACHHEAD.x - px, BEACHHEAD.z - pz) < 90.0
        guard = tuple(r.unit_id for r in iv.ashore) if near else ()
        if guard != self._beachhead_guard:
            self._beachhead_guard = guard
            self.mmo.release_outpost_troops(BEACHHEAD_ID)
            if guard:
                posts = [(*local_to_world(BEACHHEAD, x, z), BEACHHEAD.rot_deg + face) for x, z, face in POSTS]
                self.mmo.spawn_outpost_troops(BEACHHEAD_ID, [(u, i) for i, u in enumerate(guard)], posts)
        attack = iv.attack
        if attack is None or attack.at_walls or attack.vanguard_beaten:
            return
        monsters = self.world_data.monsters
        prefix = f"{OUTPOST_SPAWN_ID_PREFIX}bh~{attack.serial}~"
        x, z = local_to_world(BEACHHEAD, *VANGUARD_LOCAL)
        dist = math.hypot(x - px, z - pz)
        if attack.held:
            if any(m.alive and not m.removed for m in monsters if m.id.startswith(prefix)):
                attack.held = dist <= 110.0
                return
            line = iv.beat_vanguard()
            if line:
                self.world_history.record(line, category="world", importance=2)
                self.set_toast(line, 4.5)
                self.persist()
        elif dist <= 60.0:
            for idx, species in enumerate(VANGUARD):
                ang = math.tau * idx / len(VANGUARD) + 0.4
                sx, sz = self.world_data.resolve_collisions(x + math.sin(ang) * 3.8, z + math.cos(ang) * 3.8, player_radius=0.65)
                mid = f"{prefix}{idx}"
                monsters.append(spawn_monster(
                    species, mid, sx, sz, y=float(self.world_data.sample_ground(sx, sz)[0]), temperament="aggressive",
                    facing_deg=180.0, seed=zlib.crc32(mid.encode("utf-8")) & 0x7FFFFFFF, level=VANGUARD_LEVEL + idx % 3,
                ))
            attack.held = True

    def _handle_beachhead_prop(self) -> None:
        """`[F]` at the beachhead's banner: take command when the Host is at the walls, else see to the army."""
        iv = self.profile.emergence.frontier_outposts.host.invasion
        if iv.can_command():
            self._open_invasion_battle()
        elif iv.held:
            self._open_castle_court("invasion", only="WYRMWATCH", at_banner=True)

    def _open_invasion_battle(self, march: bool = False) -> None:
        """Offer command of the landing, of the beachhead's defence, or of the march on the Hollow Throne (`Invasion`)."""
        from core.crown_invasion import BEACHHEAD, LANDING_COST, RETRY_HOURS, THRONE_COST
        from ui.war_table_ui import RaidSetup

        fo = self.profile.emergence.frontier_outposts
        iv = fo.host.invasion
        landing = not iv.held
        if self.war_table_ui.is_open or not (iv.can_march(fo) if march else iv.can_land(fo) if landing else iv.can_command()):
            return
        battle = iv.build_march(fo) if march else iv.build_landing(fo) if landing else iv.build_defence(fo)
        ours = [u for u in battle.units if u.side == "garrison"]
        sent = sum(u.source == "troop" for u in ours)
        heroes, crew = (sum(u.source == s for u in ours) for s in ("hero", "volunteer"))
        side = [f"{n} {one if n == 1 else many}" for n, one, many in (
            (sent, "regiment", "regiments"), (heroes, "band of explorers", "bands of explorers"), (crew, "ship's crew", "ships' crews")) if n]
        sides = [f"Your side: {', '.join(side)}.", f"The Host: {len(battle.units) - len(ours)} regiments."]
        if march:
            lord = fo.host.tide.warlord
            stakes = sides + [
                f"Win: {lord.name} dies, and the realm is at peace for a long while.",
                f"Lose: survivors fall back to {BEACHHEAD.name}. The front is thrown back.",
                f"Either way it costs {format_copper(THRONE_COST)} from the war chest.",
                "Destroyed regiments are gone for good.",
            ]
            words = {
                "heading": "The Battle of the Hollow Throne", "title": "The Hollow Throne", "sides": f"The Crown's army against {lord.full}",
                "ask": "Will you end this war?", "away": f"Not now: the army waits at {BEACHHEAD.name}.",
                "lost": "The Throne Still Stands", "stay": "You have come too far to turn round now.",
            }
        elif landing:
            stakes = sides + [
                f"Win: {BEACHHEAD.name}, a fort of your own on the Far Shore.",
                "Lose: survivors sail home. Destroyed regiments are gone.",
                f"Either way the ships cost {format_copper(LANDING_COST)} from the war chest.",
                f"After a defeat new ships take {int(RETRY_HOURS)} hours.",
            ]
            words = {
                "heading": "The Landing at Wyrmfall Strand", "title": "The Landing", "sides": "The Crown's army against the Host",
                "ask": "Will you lead the landing?", "away": "Not now: the army waits at Coral Cove.",
                "lost": "Thrown Back into the Sea", "stay": "The ships cannot come back in under fire.",
            }
        else:
            stakes = sides + [
                f"Win: {BEACHHEAD.name} stands, and its regiments gain experience.",
                "Lose: the fort is gone and survivors sail home.",
                "Once you take command, the result stands.",
            ]
            words = {
                "heading": f"The Defence of {BEACHHEAD.name}", "title": "The Host Is at the Walls!",
                "sides": f"Tier {iv.tier} beachhead against the Host", "away": "Not now: its captains will fight without you.",
                "lost": f"{BEACHHEAD.name} Has Fallen", "stay": "There is only the sea behind you.",
            }

        def _begin() -> bool:
            if not (iv.begin_march(fo, battle) if march else iv.begin(fo, battle)):
                return False
            self.persist()
            return True

        def _dismiss() -> None:
            if iv.battle is None:
                iv.live = False

        iv.live = True  # the Host waits while the player decides
        self.castle_court_ui.close()
        self._war_table_site, self._raid_site = "", ""
        self.war_table_ui.open_raid(RaidSetup(
            battle, stakes, begin=_begin, settle=lambda: self._settle_invasion(landing, march), checkpoint=self.persist, dismiss=_dismiss, words=words,
        ))

    def _settle_invasion(self, landing: bool, march: bool = False) -> list[str]:
        """Apply the battle the player commanded and pay for a victory. Returns lines for the result screen."""
        from core.crown_invasion import ATTACK_BOUNTY, LANDING_BOUNTY, THRONE_BOUNTY

        em = self.profile.emergence
        report = em.frontier_outposts.host.invasion.settle(em.frontier_outposts)
        if report is None:
            return []
        em.rumors.post(report.line, origin_biome="coast")
        notes = list(report.notes)
        if report.won:
            copper, xp, standing = THRONE_BOUNTY if march else LANDING_BOUNTY if landing else ATTACK_BOUNTY
            self.profile.currency.add(copper)
            self._award_experience(xp, persist=False)
            em.factions.adjust("crownwatch", standing, reason="took the Hollow Throne" if march else "landed on the Far Shore" if landing else "held the beachhead")
            self.inventory_ui.refresh_currency()
            notes.insert(0, f"The King's reward: {format_copper(copper)} and {xp} XP.")
            self._landing_won = landing
        self._interaction_frame_cache = None
        self._sync_frontier_outposts()
        self.persist()
        return notes

    def _answer_far_alarm(self) -> None:
        """A fort at home is under attack while the player is on the Far Shore: Orlan offers passage, once a raid."""
        from core.frontier_outposts_site import OUTPOST_SITE_BY_ID

        sid = self._far_alarm
        if not sid:
            return
        fo = self.profile.emergence.frontier_outposts
        if self.current_zone != "overworld" or not farshore.is_far(self.player.x) or not fo.can_command(sid):
            self._far_alarm = ""
            return
        if not self.is_hud_unobstructed or self.side_job_modal.is_open or any(m.engaged and m.alive for m in self.world_data.monsters):
            return  # ask once the fighting is over
        self._far_alarm = ""
        self._confirm_side_job(
            "Orlan's Signal",
            f"A flare goes up over the landing. Raiders are attacking {OUTPOST_SITE_BY_ID[sid].name}.\n\nSail home to Coral Cove with Orlan at once?",
            lambda: self.sail("coral_cove"),
        )

    def _handle_stronghold_prop(self, sid: str) -> None:
        """Handle `[F]` at the war totem of one of the Host's strongholds: raze it, sabotage it or look it over."""
        from core.currency import format_copper
        from core.frontier_outposts import SABOTAGE_STANDING, SABOTAGE_XP, war_spoils_bounty
        from core.host_strongholds import SABOTAGE_HOURS, SABOTAGED_LEVELS, STRONGHOLD_BY_ID

        holds = self.profile.emergence.frontier_outposts.host.strongholds
        spec = STRONGHOLD_BY_ID.get(str(sid))
        if spec is None:
            return

        def _done(line: str, standing: int, why: str, toast: str) -> None:
            self._interaction_frame_cache = None
            _, fac_line = self.profile.emergence.factions.adjust("crownwatch", standing, reason=f"{why} {spec.site.name}")
            self.world_history.record(line, category="world", importance=2)
            if fac_line:
                self.world_history.record(fac_line, category="world", importance=1)
            self.profile.emergence.rumors.post(line, origin_biome="coast")
            self._sync_frontier_outposts()
            self.persist()
            self.set_toast(toast, 5.5)

        if holds.can_raze(sid):
            def _do_raze() -> None:
                line = holds.raze(sid)
                if not line:
                    return
                coin, xp, standing = (v * (2 if sid == "hs_seat" else 1) for v in war_spoils_bounty(5))
                self.profile.currency.add(coin)
                self._award_experience(xp, persist=False)
                _done(line, standing, "razed", f"You burned {spec.site.name}! {spec.razed} War spoils: {format_copper(coin)} and +{xp} XP.")

            self._confirm_side_job(f"Raze {spec.site.name}", f"Nobody is left to defend it.\n\nBurn the {spec.kind} of the Host to the ground? {spec.razed}", _do_raze)
            return
        if holds.can_sabotage(sid):
            def _do_sabotage() -> None:
                line = holds.sabotage(sid)
                if not line:
                    return
                for m in self.world_data.monsters:
                    if m.alive and m.id.startswith(f"outpost~hs~{sid}~"):
                        m.set_level(m.level - SABOTAGED_LEVELS, heal_to_full=False)
                self._award_experience(SABOTAGE_XP, persist=False)
                _done(line, SABOTAGE_STANDING, "sabotaged", f"The {spec.target} are wrecked. {spec.site.name} is crippled for {int(SABOTAGE_HOURS)} hours!")

            self._confirm_side_job(
                f"Sabotage {spec.site.name}",
                f"{holds.status_text(sid)} {spec.gives}\n\nWreck its {spec.target} (+{SABOTAGE_XP} XP)? For {int(SABOTAGE_HOURS)} hours it will be half "
                "as much use to the Host, and its garrison weaker. Kill the whole garrison to raze it.",
                _do_sabotage,
            )
            return
        self.set_toast(f"{spec.site.name}: {holds.status_text(sid)}", 4.0)

    def _update_holdings_events(self, dt: float) -> None:
        """Toast the owner events (raid begun, fort lost, troops deserted), put the rest in chat, and keep open holdings windows live."""
        self._holdings_event_timer += dt
        if self._holdings_event_timer < 1.5:
            return
        self._holdings_event_timer = 0.0
        fo = self.profile.emergence.frontier_outposts
        for ev in fo.holdings.pop_events():
            if ev.get("kind") not in ("raid", "lost", "deserted", "siege", "beachhead"):  # finished works, wagons, scouts: chat only
                self.mmo.push_system(str(ev.get("text", "")), rgb=(224, 206, 156))
                continue
            if ev.get("kind") == "raid" and not fo.can_command(str(ev.get("site_id", ""))):
                continue  # already decided, e.g. while the player slept
            if ev.get("kind") == "raid" and farshore.is_far(self.player.x):
                self._far_alarm = str(ev.get("site_id", ""))
            if ev.get("kind") == "siege" and not fo.crown.can_command():
                continue
            self.set_toast(str(ev.get("text", "")), 5.0)
        self._answer_far_alarm()
        if self.fort_command_ui.is_open:
            self._refresh_fort_command()
        if self.holdings_ui.is_open:
            self._refresh_holdings_ledger()
        self._refresh_castle_court()

    def _unlock_inn_station(self, station_id: str, npc=None) -> None:
        st = self.profile.emergence.inn_stations
        if self.tavern_data.owned_room_number is None:
            msg = "Buy a permanent room at The Pinecrest Inn (2g 50s) first so your stations have a stash!"
            if npc is not None:
                self.mmo.push_dialogue(npc.name, "Tavern", msg, rgb=(255, 228, 152))
            self.set_toast(msg, 3.6)
            return
        ok, msg = st.unlock_station(station_id, self.profile.inventory, self.profile.currency)
        if ok:
            self._sync_inn_stations()
            self.inventory_ui.refresh()
            self.persist()
            if npc is not None:
                spec = STATION_BY_ID.get(station_id)
                if spec is not None:
                    self.mmo.push_dialogue(
                        npc.name,
                        "Tavern",
                        f"I'll have your {spec.name} set up right out back behind the inn!",
                        rgb=(255, 228, 152),
                    )
        self.set_toast(msg, 3.6)

    def _open_inn_stations_menu(self, npc) -> None:
        """Open Bramwell's submenu to purchase or check any of the three backyard refining stations."""
        st = self.profile.emergence.inn_stations
        short_names = {
            "herb_rack": "Herb Rack",
            "aging_cask": "Aging Cask",
            "smelting_crucible": "Crucible",
        }
        options: list[NpcMenuOption] = []
        for spec in INN_STATIONS:
            short = short_names.get(spec.station_id, spec.name)
            if st.is_unlocked(spec.station_id):
                def _show_installed(s=spec) -> None:
                    acc = st.accums.get(s.station_id, 0.0)
                    self.set_toast(
                        f"{s.name} (behind the inn): {s.blurb} ({acc:.1f}h / {s.interval_hours:.0f}h)",
                        3.8,
                    )

                options.append(
                    NpcMenuOption(f"{short} (Built)", _show_installed, ROW_COLOR_TALK, TXT_COLOR_LIGHT)
                )
            else:
                cost = format_copper(spec.cost_copper)
                lbl = f"{short} ({cost}, {spec.raw_qty} {spec.raw_good})"
                options.append(
                    NpcMenuOption(
                        lbl,
                        lambda sid=spec.station_id, n=npc: self._unlock_inn_station(sid, n),
                        ROW_COLOR_ACTION,
                        TXT_COLOR_GOLD,
                    )
                )
        self.npc_menu_ui.open_menu("Inn Stations", options, target=npc)

    def _handle_inn_room_stations(self) -> None:
        st = self.profile.emergence.inn_stations
        nxt = st.next_locked()
        if nxt is None:
            self.set_toast(st.status_summary(), 3.6)
            return
        self._unlock_inn_station(nxt.station_id)

    def _handle_inn_station_prop(self, station_id: str) -> None:
        st = self.profile.emergence.inn_stations
        spec = STATION_BY_ID.get(station_id)
        if spec is None or not st.is_unlocked(station_id):
            return
        acc = st.accums.get(station_id, 0.0)
        left = max(0.0, spec.interval_hours - acc)
        self.set_toast(
            f"{spec.name}: {spec.blurb} Next cycle in ~{left:.1f}h (refined {st.total_refined}x total).",
            3.8,
        )

    def _on_stash_changed(self) -> None:
        self._sync_equipped_gear()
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
        # Instant MMO-style rest: full HP restore and Well-Rested buff without skipping world time.
        self.combat.hp = self.combat.max_hp
        self.profile.spellbook.restore_all()
        self.well_rested_until = self.elapsed + 600.0  # 10 minutes of Well-Rested!
        self.persist()
        self.set_toast(
            f"Rested in Room {rm.room_number}! Full HP ({self.combat.hp}/{self.combat.max_hp}), Well-Rested!",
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

    def _close_all_windows(self) -> None:
        """Close every open window (modals, Catch Book, pack, mercenary bag); nothing reopens afterwards."""
        self._history_pre_inv_open = False  # so closing the Chronicle doesn't bring the pack back
        if self.full_map.is_open:
            self.toggle_full_map()
        self.modals.close_all()
        if self.inventory_ui.is_open:
            self.inventory_ui.close()
        if self.mercenary_inv_ui.visible:
            self.mercenary_inv_ui.hide()

    def travel_to_outpost(self, site_id: str) -> str | None:
        """Click-on-map waypoint travel to an established Frontier Outpost, or to the player's own fort under attack."""
        from core.frontier_outposts_site import OUTPOST_SITE_BY_ID, local_to_world

        reason = self.fast_travel_blocked_reason()
        if reason is not None:
            if not self.full_map.is_open:
                self.set_toast(reason, 3.4)
            return reason
        fo = self.profile.emergence.frontier_outposts
        ok, why = fo.can_travel_to(site_id)
        if not ok:
            if not self.full_map.is_open:
                self.set_toast(why, 3.4)
            return why
        site = OUTPOST_SITE_BY_ID.get(site_id)
        if site is None:
            return None
        self._close_all_windows()
        self.fishing.cancel()
        self.mining.cancel()
        self.combat.clear_projectiles(currency=self.profile.currency)
        self.combat_vis.clear_projectiles()
        if self.current_zone == "tomb":
            self.exit_tomb()
        if self.current_zone != "overworld" and self.zones.get(self.current_zone) is not None:
            self.exit_interior(self.current_zone)
        tx, tz = local_to_world(site, 0.0, -2.55)
        tx, tz = self.world_data.resolve_collisions(tx, tz, player_radius=0.38)
        facing = math.degrees(math.atan2(site.x - tx, site.z - tz))
        self.player.teleport(tx, tz, facing)
        self.world_history.record(f"You traveled via frontier waypoint to {site.name}.", category="travel")
        self.cam_rig.snap_to(self.player, yaw_deg=facing)
        self._sync_mercenary_to_active_zone()
        self._last_merc_biome = site.primary_biome
        if fo.can_command(site_id):
            self.set_toast(f"You reach {site.name} in the thick of the raid. Press [F] to take command!", 5.0)
        else:
            self.set_toast(f"Traveled to {site.name}!", 3.2)

    def fast_travel(self, biome_key: str) -> str | None:
        reason = self.fast_travel_blocked_reason()
        if reason is not None:
            if not self.full_map.is_open:
                self.set_toast(reason, 3.4)
            return reason
        self._close_all_windows()
        self.fishing.cancel()
        self.mining.cancel()
        self.combat.clear_projectiles(currency=self.profile.currency)
        self.combat_vis.clear_projectiles()
        if self.current_zone == "tomb":
            self.exit_tomb()
        if self.current_zone != "overworld" and self.zones.get(self.current_zone) is not None:
            self.exit_interior(self.current_zone)
        spot = FAST_TRAVEL_SPOTS[biome_key]
        self.player.teleport(spot.x, spot.z, spot.facing_deg)
        self.world_history.record(f"You traveled to {spot.label}.", category="travel")
        self.cam_rig.snap_to(self.player, yaw_deg=spot.cam_yaw_deg)
        self._sync_mercenary_to_active_zone()
        self._last_merc_biome = biome_key
        self.set_toast(f"Fast-traveled to {spot.label}")
        from assets.monsters.mercenary import merc_dialogue_key_for_biome

        if (
            self.active_mercenary is not None
            and self.active_mercenary.species_id == "merc_rogue"
            and biome_key == "crownwatch"
            and random.random() < 0.45
        ):
            self._schedule_zone_remark("town_lay_low", chance=0.50)
        else:
            self._schedule_zone_remark(merc_dialogue_key_for_biome(biome_key), chance=0.42)

    # Seconds between the blue swirl starting and the party arriving in the temple (swirl lasts ~1.6s).
    PORTAL_TELEPORT_DELAY: float = 1.25

    def portal_blocked_reason(self) -> str | None:
        """Why Wizard's Portal cannot open here (it honors the fast-travel gates; no overrides yet)."""
        if getattr(self, "_portal_pending", None) is not None:
            return "Wizard's Portal is already unfolding!"
        if self.current_zone == "temple":
            return "You are already standing in Crownwatch Temple."
        return self.fast_travel_blocked_reason()

    def _equipped_staff_spell_id(self) -> str:
        getter = getattr(self.combat.weapon, "get_active_spell", None)
        spell = getter() if callable(getter) else None
        return str(getattr(spell, "id", "") or "")

    def _begin_portal_teleport(self) -> None:
        """Start the post-swirl countdown; the party is moved once it elapses."""
        self._portal_pending = self.PORTAL_TELEPORT_DELAY

    def _update_portal_teleport(self, dt: float) -> None:
        if self._portal_pending is None:
            return
        if self.combat.is_ko:
            self._portal_pending = None
            return
        self._portal_pending -= dt
        if self._portal_pending <= 0.0:
            self._portal_pending = None
            self._teleport_party_to_temple()

    def _teleport_party_to_temple(self) -> None:
        """Wizard's Portal: unwind the current zone, then land the party mid-aisle inside Crownwatch Temple."""
        self._close_all_windows()
        self.fishing.cancel()
        self.mining.cancel()
        self.combat.clear_projectiles(currency=self.profile.currency)
        self.combat_vis.clear_projectiles()
        if self.current_zone == "tomb":
            self.exit_tomb()
        if self.current_zone != "overworld" and self.zones.get(self.current_zone) is not None:
            self.exit_interior(self.current_zone)
        self.enter_interior("temple", spawn_override=TEMPLE_PORTAL_SPAWN)
        self.world_history.record("You stepped through Wizard's Portal into Crownwatch Temple.", category="travel")
        self.set_toast("Wizard's Portal carries your party into Crownwatch Temple.", 3.2)

    def _on_tomb_minimap_closed(self) -> None:
        """Close button on the Tomb minimap: stay hidden until [M] brings it back."""
        self.tomb_map_mode = "off"

    def _on_overworld_minimap_closed(self) -> None:
        """Close button on the Overworld minimap: switch map mode to Off (next [M] shows the minimap again)."""
        if self.overworld_map_mode == "minimap":
            self.overworld_map_mode = "off"

    def _on_indoor_clock_closed(self) -> None:
        """Close button on the zone & time pill: switch the current area's map mode to Off."""
        setattr(self, self._map_mode_attr, "off")

    def _overworld_map_coords(self) -> tuple[float, float, float, float, str | None]:
        """Resolve `(x, y, z, facing_deg, location_label)` for the Full Overworld Map."""
        from world.overworld_data import sample_terrain_height

        return resolve_overworld_map_coords(
            self.current_zone,
            self.zones.get(self.current_zone),
            self.player.x,
            self.player.y,
            self.player.z,
            self.player.facing_deg,
            terrain_height_fn=sample_terrain_height,
        )

    @property
    def _map_mode_attr(self) -> str:
        """Name of the attribute holding the current area's map mode."""
        if self.current_zone in ("overworld", "tomb", "cinder_city"):
            return f"{self.current_zone}_map_mode"
        return "indoor_map_mode"

    def _map_location_name(self) -> str:
        """Current area's name for the zone & time pill."""
        if self.current_zone == "overworld":
            return BIOME_DISPLAY_NAMES[dominant_biome(self.player.x, self.player.z)]
        if self.current_zone == "tomb":
            return self.tomb_dungeon.display_name
        if self.current_zone == "cinder_city":
            return self.cinder_city_data.district_label(self.player.x, self.player.z).split("—")[0].strip()
        zspec = self.zones.get(self.current_zone)
        return (zspec.display_name if zspec is not None else "") or self.current_zone.replace("_", " ").title()

    def cycle_map_mode(self) -> None:
        """Cycle map display on [M]: minimap -> full -> zone & time pill -> off (buildings have no minimap)."""
        zspec = self.zones.get(self.current_zone)
        if zspec is not None and zspec.no_map_toast:
            self.set_toast(zspec.no_map_toast, 2.2)
            return
        attr = self._map_mode_attr
        mode = "full" if self.full_map.is_open else getattr(self, attr)
        if mode == "full" and not self.full_map.is_open:
            mode = "off"  # another window closed the full map
        next_mode = next_map_mode(mode, has_minimap=attr != "indoor_map_mode")
        if (next_mode == "full") != self.full_map.is_open:
            self.toggle_full_map()
        if next_mode != "full":
            setattr(self, attr, next_mode)  # `_tick_hud` shows the matching corner panel

    def toggle_full_map(self) -> None:
        if self.full_map.is_open:
            self.full_map.close_map()
            if self.current_zone == "overworld":
                self.overworld_map_mode = "off"
            elif self.current_zone == "cinder_city":
                self.cinder_city_map_mode = "off"
            self.mmo_vis.set_visible(self.show_hud and self.current_zone == "overworld")
            self.combat_vis.set_ui_visible(self.show_hud)
        else:
            self.show_help = False
            self.help_root.enabled = False
            self.mmo_vis.set_visible(False)
            self.combat_vis.set_ui_visible(False)
            self.overworld_minimap.set_visible(False)
            self.cinder_city_minimap.set_visible(False)
            self.indoor_clock.set_visible(False)
            if self.current_zone == "tomb":
                self.full_map.open_tomb_map(
                    self.tomb_dungeon,
                    self.tomb_scene.current_room_id,
                    self.player.x,
                    self.player.y,
                    self.player.z,
                    facing_deg=self.player.facing_deg,
                )
            elif self.current_zone == "cinder_city":
                self.cinder_city_map_mode = "full"
                self.full_map.open_city_map(
                    self.cinder_city_data,
                    self.player.x,
                    self.player.y,
                    self.player.z,
                    facing_deg=self.player.facing_deg,
                )
            else:
                if self.current_zone == "overworld":
                    self.overworld_map_mode = "full"
                mx, my, mz, mfacing, loc_label = self._overworld_map_coords()
                self.full_map.open_overworld_map(
                    self.world_data,
                    self.profile,
                    mx,
                    my,
                    mz,
                    mfacing,
                    on_travel_outpost=self.travel_to_outpost,
                    on_travel_biome=self.fast_travel,
                    location_label=loc_label,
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
            self.atmo.set_outdoor_enabled(
                self.current_zone in ("overworld", "cinder_city")
                or (self.current_zone == "tomb" and self.active_dungeon_theme == "shattered_keep")
            )
            self.mmo_vis.set_visible(self.show_hud and self.current_zone == "overworld")
            self.combat_vis.set_world_visible(True)
            self.combat_vis.set_ui_visible(self.show_hud)
        else:
            # The book is full-screen: close the pack / mercenary bag / modals and hide the camera.ui buff strips
            # (their `update` is skipped while the book is open, so they would otherwise bleed through).
            self._close_all_windows()
            self.buff_bar_ui.root.enabled = False
            self.summon_buff_bars_ui.update((), show_hud=False, anchor_x=0.0, anchor_y=0.0)
            if self._pet_vis is not None:
                self._pet_vis.update(0.0, 0.0, visible=False)  # the studio stage shows only the Catch Book specimen
            self.hud_root.enabled = False
            self.mmo_vis.set_visible(False)
            self.combat_vis.set_world_visible(False)
            self.combat_vis.set_ui_visible(False)
            self.atmo.apply_studio_lighting()
            self.catch_book.open_book()

    def _handle_fish_button(self) -> None:
        """Cast or reel, depending on the fishing session's state, and hand out the catch."""
        if not self.fishing.is_active:
            if self.profile.inventory.get_equipped("profession", "fishing_rod") is None:
                self.set_toast("Equip a Fishing Rod in your inventory [I] (double-click) to fish!", 2.6)
                return
            st = self.atmo.update(
                self.time_of_day,
                self.elapsed,
                Vec3(self.player.x, self.player.y, self.player.z),
                fog_offset=self.cam_rig.extra_distance,
            )
            from assets.items.tool_catalog import equipped_tool_tier

            rod_tier = equipped_tool_tier(self.profile.inventory, "fishing_rod")
            pond = self.profile.pond
            if pond.unlocked and pond.near(self.player.x, self.player.z):
                ok, msg = self._cast_into_pond(rod_tier)
            else:
                ok, msg = self.fishing.try_cast(
                    self.player.x,
                    self.player.z,
                    self.player.facing_deg,
                    self.world_data,
                    st.phase_name,
                    self.profile,
                    tool_tier=rod_tier,
                )
            if ok:
                self.player.clear_emote()
                if not self.fishing.from_pond:
                    self.fishing.wait_duration *= self.profile.emergence.fishing_wait_multiplier(self.fishing.biome)
                self.player.facing_deg = self.fishing.cast_deg
                self.player.vx = 0.0
                self.player.vz = 0.0
            else:
                self.set_toast(msg, 2.4)
        else:
            msg, res = self.fishing.attempt_reel(self.profile)
            if res is not None:
                if self.fishing.from_pond:
                    caught = self.profile.pond.next_catch(self._pond_rod_tier)
                    if caught is not None:
                        self.profile.pond.take(caught[0])
                self._stash_ingredient(res.species.id, res.is_shiny)
                if res.species.biome == "savannah" and not self.fishing.from_pond:
                    self._gain_standing("hearthwind", 1, "fished the waterholes")
                beat_pb, _ = self.profile.emergence.record_fish_catch("You", res.species.name, res.size_cm)
                if beat_pb:
                    self._note_mail_deed("big_fish", f"{res.species.name} ({res.size_cm:.1f} cm)", res.species.biome)
                self.profile.emergence.festivals.record_midsummer_catch(
                    res.species.name, res.size_cm, self.world_history.calendar.year
                )
                prog_q, done_notices = self.quest_log.record_gather(
                    "fish",
                    item_id=getattr(res.species, "species_id", None),
                    item_name=res.species.name,
                    biome_id=res.species.biome,
                    amount=1,
                )
                if prog_q:
                    self._refresh_quest_log_ui()
                self.persist()
                notice_tag = f"  [Quest Complete: {done_notices[0].title}!]" if done_notices else ""
                pb_tag = "  [NEW PERSONAL BEST!]" if beat_pb else ""
                self.mmo.push_system(msg + pb_tag + notice_tag, rgb=(142, 232, 194))
                self.mmo.notify_local_player_catch(
                    self.player.x,
                    self.player.z,
                    res.species,
                    res.size_cm,
                    res.is_shiny,
                    is_new_pb=beat_pb,
                    announce=False,
                )
                if res.is_shiny or res.species.rarity in ("rare", "mythic"):
                    self.profile.emergence.record_event(
                        f"You landed a {res.size_cm:.0f} cm {res.species.name} in {HABITAT_NAMES.get(res.species.biome, res.species.biome).title()}"
                    )
                    self.persist()
            elif msg:
                self.mmo.push_system(msg, rgb=(176, 212, 236))

    def _handle_mine_button(self) -> None:
        if not self.mining.is_active:
            if self.profile.inventory.get_equipped("profession", "pickaxe") is None:
                self.set_toast("Equip a Pickaxe in your inventory [I] (double-click) to mine!", 2.6)
                return
            b_id = dominant_biome(self.player.x, self.player.z) if self.current_zone == "overworld" else self.active_dungeon_theme
            from assets.items.tool_catalog import equipped_tool_tier

            pick_tier = equipped_tool_tier(self.profile.inventory, "pickaxe")
            ok, msg = self.mining.try_start(
                self.player.x,
                self.player.z,
                self.active_deposits,
                self.profile,
                world_chip_mult=self.profile.emergence.mining_chip_multiplier(b_id),
                tool_tier=pick_tier,
            )
            if ok:
                self.player.clear_emote()
                if self.mining.target_deposit is not None:
                    self.mining.chip_duration *= self.profile.emergence.mining_chip_multiplier(self.mining.target_deposit.biome)
                self.player.facing_deg = self.mining.mine_deg
                self.player.vx = 0.0
                self.player.vz = 0.0
            else:
                self.set_toast(msg, 2.4)
        else:
            msg, res = self.mining.attempt_strike(self.profile)
            if res is not None:
                self._stash_mineral(res.mineral.id, res.is_shiny)
                extra = self.profile.emergence.mining_bonus_minerals(res.mineral.biome)
                if extra:
                    self._stash_mineral(res.mineral.id)
                    msg += f" The brimming vein splits off {extra} more!"
                prog_q, done_notices = self.quest_log.record_gather(
                    "mine",
                    item_id=getattr(res.mineral, "species_id", None),
                    item_name=res.mineral.name,
                    biome_id=res.mineral.biome,
                    amount=1,
                )
                if prog_q:
                    self._refresh_quest_log_ui()
                self.persist()
                notice_tag = f"  [Quest Complete: {done_notices[0].title}!]" if done_notices else ""
                self.mmo.push_system(msg + notice_tag, rgb=(246, 186, 102))
                self.mmo.notify_local_player_mine(
                    self.player.x,
                    self.player.z,
                    res.mineral.name,
                    res.carats,
                    res.is_shiny,
                    res.mineral.rarity,
                    in_tomb=(self.current_zone == "tomb"),
                    announce=False,
                )
            elif msg:
                self.mmo.push_system(msg, rgb=(228, 192, 146))

    def _stash_ingredient(self, species_id: str, shiny: bool = False) -> None:
        """Every gathered fish/herb also lands in the pack as a stackable Cooking ingredient."""
        from assets.items.cooking_items import add_ingredient_to_inventory

        if add_ingredient_to_inventory(self.profile.inventory, species_id, 1, shiny=shiny):
            self.inventory_ui.refresh()
        else:
            self.set_toast("Your pack is full - the ingredient was left behind.", 2.6)

    def _stash_mineral(self, mineral_id: str, shiny: bool = False) -> None:
        """Every mined mineral lands in the pack as a stackable Forgecraft material."""
        from assets.items.forgecraft_items import add_mineral_to_inventory

        if add_mineral_to_inventory(self.profile.inventory, mineral_id, 1, shiny=shiny):
            self.inventory_ui.refresh()
        else:
            self.set_toast("Your pack is full - the mineral was left behind.", 2.6)

    def _recharge_staves_from_crystal(self, amount: int) -> int:
        """Restore up to `amount` staff charges across equipped and packed staves."""
        budget = max(0, int(amount))
        restored = 0
        staves = [
            it
            for it in self.profile.inventory.active_bag.slots
            if it is not None and getattr(it, "max_charges", 0) > 0 and it.charges < it.max_charges
        ]
        staves.sort(key=lambda it: (0 if it.equipped else 1))
        for st in staves:
            if budget <= 0:
                break
            need = int(st.max_charges) - int(st.charges)
            give = min(need, budget)
            st.charges += give
            budget -= give
            restored += give
        if restored > 0:
            self._sync_equipped_gear()
        return restored

    def open_cooking(self) -> None:
        """Open the campfire Cooking / Alchemy window beside the player inventory."""
        if self.cooking_ui.is_open:
            return
        self._cooking_pre_inv_open = self.inventory_ui.is_open
        if self.inventory_ui.is_open:
            self.inventory_ui.refresh()
        else:
            self.inventory_ui.open()
        self.inventory_ui.set_tab("inventory")
        self.inventory_ui.set_tabs_locked(True)
        self.cooking_ui.open()

    def _on_cooking_inventory_changed(self) -> None:
        self.inventory_ui.refresh()
        self.persist()

    def _on_craft_completed(self, profession_id: str, item_id: str, item_name: str, amount: int) -> None:
        cur_b = dominant_biome(self.player.x, self.player.z) if self.current_zone == "overworld" else self.current_zone
        prog_q, done_notices = self.quest_log.record_craft(
            profession_id,
            item_id=item_id,
            item_name=item_name,
            biome_id=cur_b,
            amount=amount,
        )
        if prog_q:
            self._refresh_quest_log_ui()
        if done_notices:
            q = done_notices[0]
            self.set_toast(f"Quest Complete: {q.title}! {story_quests.turn_in_verb(self.quest_log, q)} {q.turn_in_label} to turn in.", 3.6)

    def _open_chronicle_from_inventory(self) -> None:
        """Globe button in the Inventory header: hide the pack, show the Chronicle on its Economy tab."""
        self._history_pre_inv_open = True
        self.inventory_ui.close()
        self.history_book_ui.open(
            self.world_history,
            self.profile.emergence.item_market,
            self.profile.emergence.guilds,
            self.profile.emergence.frontier_outposts,
        )
        self.history_book_ui.set_category("economy")

    def _on_history_book_closed(self) -> None:
        if self._history_pre_inv_open:
            self._history_pre_inv_open = False
            self.inventory_ui.open()

    def _on_cooking_closed(self) -> None:
        self.inventory_ui.set_tabs_locked(False)
        if not self._cooking_pre_inv_open and self.inventory_ui.is_open:
            self.inventory_ui.close()
        self.inventory_ui.refresh()
        self.persist()

    def _handle_garden_bed(self, idx: int) -> None:
        """[F] beside a herb bed: plant, inspect or harvest."""
        plot = self.profile.garden
        now = self.world_history.calendar.total_hours
        bed = plot.beds[idx]
        if not plot.unlocked:
            self.set_toast("This bed belongs to the inn. Ask Bramwell about the garden.", 3.0)
            return
        stage = bed.stage(now)
        if stage == 0:
            if plot.rent_due(now):
                self.set_toast("Your garden share is due. Settle up with Bramwell before planting.", 3.2)
                return
            self._open_planting_menu(idx)
            return
        if stage < 3:
            if not bed.watered_today(now):
                ok, msg = plot.water(idx, now)
                if ok:
                    self.mmo.push_system(msg, rgb=(142, 224, 248))
                    self.persist()
                else:
                    self.set_toast(msg, 2.8)
                return
            name = HERB_BY_ID[bed.herb_id].name
            self.set_toast(f"{name} is growing (watered today) - about {math.ceil(bed.hours_left(now))} hours to go.", 3.0)
            return
        from assets.items.tool_catalog import equipped_tool_tier

        tier = equipped_tool_tier(self.profile.inventory, "sickle")
        ok, msg = plot.harvest(idx, self.profile.inventory, self.profile, tier, now)
        if ok:
            self.mmo.push_system(msg, rgb=(156, 232, 152))
            self.inventory_ui.refresh()
            self.persist()
        else:
            self.set_toast(msg, 2.8)

    def _open_planting_menu(self, idx: int, page: int = 0) -> None:
        herbs = plantable_herbs(self.profile.inventory)
        has_fest_seed = bool(self.profile.emergence.festivals.festival_seed_ready)
        if not herbs and not has_fest_seed:
            self.set_toast("You need a gathered herb in your pack to plant.", 2.8)
            return

        def _plant(herb_id: str) -> None:
            _ok, msg = self.profile.garden.plant(
                idx, herb_id, self.profile.inventory, self.world_history.calendar.total_hours
            )
            self.set_toast(msg, 2.6)
            self.inventory_ui.refresh()
            self.persist()

        def _plant_festival_seed() -> None:
            import zlib
            from assets.professions.herbalism import HERB_CATALOG

            pool = [h for h in HERB_CATALOG if h.rarity in ("uncommon", "rare")]
            now_h = self.world_history.calendar.total_hours
            picked = pool[zlib.crc32(f"fseed:{now_h:.1f}".encode()) % len(pool)]
            ok, msg = self.profile.garden.plant(
                idx, picked.id, self.profile.inventory, now_h, consume_item=False, festival_seed=True
            )
            if ok:
                self.profile.emergence.festivals.festival_seed_ready = False
                self.mmo.push_system(msg, rgb=(176, 244, 152))
                self.persist()
            else:
                self.set_toast(msg, 2.8)

        per_page = 6
        pages = max(1, (len(herbs) + per_page - 1) // per_page)
        options = []
        if has_fest_seed and page == 0:
            options.append(
                NpcMenuOption("Plant Spring Festival Seed!", _plant_festival_seed, ROW_COLOR_ACTION, TXT_COLOR_GOLD)
            )
        options.extend(
            NpcMenuOption(
                f"{name} x{qty}",
                lambda h=hid: _plant(h),
                ROW_COLOR_ACTION,
                TXT_COLOR_GOLD if hid.endswith("_shiny") else TXT_COLOR_LIGHT,
            )
            for hid, name, qty in herbs[page * per_page : (page + 1) * per_page]
        )
        if pages > 1:
            options.append(
                NpcMenuOption("More...", lambda: self._open_planting_menu(idx, (page + 1) % pages), ROW_COLOR_ALT, TXT_COLOR_GOLD)
            )
        x, z = BED_SITES[idx]
        anchor = SimpleNamespace(x=x, y=self.player.y, z=z)
        self.npc_menu_ui.open_menu("Plant which herb?", options, target=anchor)

    def _handle_compost_bin(self) -> None:
        plot = self.profile.garden
        if not plot.unlocked:
            self.set_toast("Ask Bramwell about the garden before using his compost bin.", 3.0)
            return
        items = compostable_items(self.profile.inventory)
        if not items:
            self.set_toast(
                f"Compost Bin ({plot.compost_charges}/5). Add Murky Sludge (1x) or common herbs (2x) to enrich soil.",
                3.2,
            )
            return

        def _dump(item_id: str) -> None:
            ok, msg = plot.add_compost(item_id, self.profile.inventory)
            if ok:
                self.mmo.push_system(msg, rgb=(176, 228, 134))
                self.inventory_ui.refresh()
                self.persist()
            else:
                self.set_toast(msg, 2.8)

        options = [
            NpcMenuOption(f"Compost {name} ({need}x; have {qty})", lambda i=iid: _dump(i), ROW_COLOR_ACTION, TXT_COLOR_LIGHT)
            for iid, name, qty, need in items[:6]
        ]
        cx, cz = COMPOST_POS
        self.npc_menu_ui.open_menu(
            f"Compost Bin ({plot.compost_charges}/5)", options, target=SimpleNamespace(x=cx, y=self.player.y, z=cz)
        )

    def _cast_into_pond(self, rod_tier: int) -> tuple[bool, str]:
        pond = self.profile.pond
        now = self.world_history.calendar.total_hours
        if not pond.ripe(now):
            if pond.empty:
                return False, "The pond is empty. Release some fish first."
            return False, f"Nothing is biting yet - about {math.ceil(pond.hours_left(now))} hours to go."
        caught = pond.next_catch(rod_tier)
        if caught is None:
            return False, "What's left in the pond needs a better rod."
        _idx, species, size, shiny = caught
        self._pond_rod_tier = rod_tier
        # Bobber lands inside the rim, on the side the player stands.
        cx, cz = POND_CENTER
        bx = cx + max(-1.6, min(1.6, self.player.x - cx))
        bz = cz + max(-1.1, min(1.1, self.player.z - cz))
        target = (bx, self.world_scene.fish_pond.water_y, bz)
        return True, self.fishing.cast_pond(self.player.x, self.player.z, target, (species, size, shiny), self.profile)

    def _handle_fish_pond(self) -> None:
        """[F] beside the inn pond: stock it, feed it, check on it or fish it."""
        pond = self.profile.pond
        now = self.world_history.calendar.total_hours
        if self.fishing.is_active or (pond.unlocked and pond.ripe(now)):
            self._handle_fish_button()
        elif not pond.unlocked:
            self.set_toast("This pond belongs to the inn. Ask Bramwell about it.", 3.0)
        elif not pond.empty:
            if pond.can_feed(now):
                feeds = feedable_items(self.profile.inventory)
                if feeds:
                    def _do_feed(item_id: str) -> None:
                        ok, msg = pond.feed(item_id, self.profile.inventory, now)
                        if ok:
                            self.mmo.push_system(msg, rgb=(142, 224, 248))
                            self.inventory_ui.refresh()
                            self.persist()
                        else:
                            self.set_toast(msg, 2.8)

                    options = [
                        NpcMenuOption(f"Feed {name} (have {qty})", lambda i=iid: _do_feed(i), ROW_COLOR_ACTION, TXT_COLOR_LIGHT)
                        for iid, name, qty in feeds[:6]
                    ]
                    cx, cz = POND_CENTER
                    self.npc_menu_ui.open_menu(
                        f"Feed the Pond ({pond.feed_count}/3)", options, target=SimpleNamespace(x=cx, y=self.player.y, z=cz)
                    )
                    return
            self.set_toast(f"The fish are still settling in - about {math.ceil(pond.hours_left(now))} hours to go.", 3.0)
        elif pond.rent_due(now):
            self.set_toast("Your pond share is due. Settle up with Bramwell before stocking.", 3.2)
        else:
            self._open_stocking_menu([])

    def _note_mail_deed(self, kind: str, subject: str, biome: str = "valley") -> None:
        """Record a notable player deed so realm mail may reference it days later after word travels."""
        self.profile.emergence.mailbox.note_player_deed(
            kind, subject, biome, calendar=self.world_history.calendar
        )

    def _send_player_mail(self, raw_handle: str, note_text: str) -> tuple[bool, str]:
        ok, msg = self.profile.emergence.mailbox.send_player_mail(
            raw_handle,
            note_text,
            virtual_explorers=self.profile.emergence.virtual_explorers,
            currency=self.profile.currency,
            calendar=self.world_history.calendar,
        )
        if ok:
            self.mmo.push_system(msg, rgb=(164, 224, 255))
            self.inventory_ui.refresh()
            self.persist()
        return ok, msg

    def _handle_mailbox(self, box_id: str) -> None:
        mb = self.profile.emergence.mailbox
        site = MAILBOX_BY_ID.get(box_id)

        def _open_mail(lid: str) -> None:
            letter, note = mb.open_letter(lid, self.profile.inventory, self.profile.currency, allow_claim=True)
            if letter is None:
                self.set_toast(note, 2.4)
                return
            if note:
                self.mmo.push_system(note, rgb=(246, 222, 134))
                self.inventory_ui.refresh()
            self.persist()
            self.letter_ui.open(f"{letter.subject} — {letter.sender}", letter.body)

        options = [
            NpcMenuOption(
                f"Send a Letter ({POSTAGE_COPPER}c)",
                lambda: self.compose_mail_ui.open(),
                ROW_COLOR_ACTION,
                TXT_COLOR_GOLD,
            )
        ]
        for m in mb.letters[:5]:
            tag = "[NEW] " if not m.read else ("[GIFT] " if (not m.claimed and (m.gift_copper or m.gift_item_id)) else "")
            options.append(
                NpcMenuOption(f"{tag}{m.subject} ({m.sender[:14]})", lambda lid=m.letter_id: _open_mail(lid),
                              ROW_COLOR_ACTION if not m.read else ROW_COLOR_ALT,
                              TXT_COLOR_GOLD if not m.read else TXT_COLOR_LIGHT)
            )
        anchor = SimpleNamespace(x=site.x, y=self.player.y, z=site.z) if site else SimpleNamespace(x=self.player.x, y=self.player.y, z=self.player.z)
        self.npc_menu_ui.open_menu(site.name if site else "Mailbox", options, target=anchor)

    def _handle_daily_forage(self, spot) -> None:
        ok, msg, letter = self.profile.emergence.daily_forage.collect(
            spot, self.profile.inventory, self.profile.currency, self.profile
        )
        if ok:
            self.mmo.push_system(msg, rgb=(164, 242, 188))
            self.inventory_ui.refresh()
            self.persist()
            if letter is not None:
                self.letter_ui.open(*letter)
        else:
            self.set_toast(msg, 2.8)

    def _almanac_view(self) -> dict:
        from world.flats_data import TIDE, tide_phase

        biome_id = dominant_biome(self.player.x, self.player.z) if self.current_zone == "overworld" else "valley"
        return build_almanac_view(
            profile=self.profile,
            calendar=self.world_history.calendar,
            biome_id=biome_id,
            tide_level=float(TIDE.level),
            tide_phase=tide_phase(self.time_of_day),
        )

    def _toggle_almanac(self) -> None:
        if self.almanac_ui.is_open:
            self.almanac_ui.close()
        else:
            if self.show_help:
                self.show_help = False
                self.help_root.enabled = False
            self.almanac_ui.open(self._almanac_view())

    def _on_almanac_action(self, kind: str, arg: str) -> None:
        if kind == "read_mail" and arg:
            mb = self.profile.emergence.mailbox
            letter, _note = mb.open_letter(arg, allow_claim=False)
            if letter is not None:
                self.almanac_ui.refresh(self._almanac_view())
                self.letter_ui.open(f"{letter.subject} — {letter.sender}", letter.body)

    def _perform_festival_ritual(self) -> None:
        fest = self.profile.emergence.festivals
        ok, msg, chron = fest.perform_ritual(
            self.world_history.calendar.year,
            self.profile.inventory,
            self.profile.currency,
            player_effects=self.player_effects,
            guilds=self.profile.emergence.guilds,
        )
        if ok:
            self.mmo.push_system(msg, rgb=(255, 224, 134))
            if chron:
                self.world_history.record(chron, category="inn", importance=2)
            from core.festivals import FESTIVAL_BY_ID

            _fspec = FESTIVAL_BY_ID.get(fest.active_festival_id or "")
            self._note_mail_deed("festival", _fspec.name if _fspec is not None else "the seasonal festival", "valley")
            self._sync_character_stats()
            self.inventory_ui.refresh()
            self.persist()
        else:
            self.set_toast(msg, 3.2)

    def _open_stocking_menu(self, chosen: list[str], page: int = 0) -> None:
        """Toggle 2-4 different fish, then release them."""
        fish = stockable_fish(self.profile.inventory)
        if len(fish) < MIN_STOCK:
            self.set_toast(f"You need at least {MIN_STOCK} different fish in your pack to stock the pond.", 3.2)
            return

        def _toggle(fid: str) -> None:
            if fid in chosen:
                picked = [f for f in chosen if f != fid]
            elif len(chosen) < MAX_STOCK:
                picked = [*chosen, fid]
            else:
                picked = chosen
                self.set_toast(f"The pond takes at most {MAX_STOCK} kinds.", 2.4)
            self._open_stocking_menu(picked, page)

        def _release() -> None:
            level = self.profile.get_profession("fishing").level
            ok, msg = self.profile.pond.stock(
                chosen, self.profile.inventory, level, self.world_history.calendar.total_hours
            )
            self.set_toast(msg, 3.0)
            if ok:
                self.inventory_ui.refresh()
                self.persist()

        per_page = 5
        pages = (len(fish) + per_page - 1) // per_page
        options = [
            NpcMenuOption(
                f"{'[x]' if fid in chosen else '[ ]'} {name}",
                lambda f=fid: _toggle(f),
                ROW_COLOR_ACTION,
                TXT_COLOR_GOLD if fid in chosen else TXT_COLOR_LIGHT,
            )
            for fid, name, _qty in fish[page * per_page : (page + 1) * per_page]
        ]
        if pages > 1:
            options.append(
                NpcMenuOption("More...", lambda: self._open_stocking_menu(chosen, (page + 1) % pages), ROW_COLOR_ALT, TXT_COLOR_GOLD)
            )
        if len(chosen) >= MIN_STOCK:
            options.append(NpcMenuOption(f"Release {len(chosen)} fish", _release, ROW_COLOR_ALT, TXT_COLOR_GOLD))
        x, z = POND_CENTER
        anchor = SimpleNamespace(x=x, y=self.player.y, z=z)
        self.npc_menu_ui.open_menu("Release which fish?", options, target=anchor)

    def _garden_menu_options(self, npc) -> list[NpcMenuOption]:
        """Bramwell's garden rows: ask for the bed, or pay a due season and hand it back."""
        plot = self.profile.garden
        now = self.world_history.calendar.total_hours

        def _say(line: str) -> None:
            self.mmo.push_dialogue(npc.name, "Tavern", line, rgb=(255, 228, 152))

        def _confirm(title: str, yes) -> None:
            self.npc_menu_ui.open_menu(
                title,
                [
                    NpcMenuOption("Yes", yes, ROW_COLOR_ACTION, TXT_COLOR_GOLD),
                    NpcMenuOption("No", lambda: _say("No harm done."), ROW_COLOR_LEAVE, TXT_COLOR_LIGHT),
                ],
                target=npc,
            )

        def _rent() -> None:
            ok, msg = plot.agree(now, self.profile.currency)
            if ok:
                _say("It's yours. Plant what you like.")
                self.inventory_ui.refresh_currency()
                self.persist()
            self.set_toast(msg, 3.0)

        def _ask() -> None:
            fee = plot.entry_fee(now)
            terms = f"{fee}c now for this season" if fee else "This season's on me"
            _say(
                f"We share the garden out back. {terms}, then {SEASON_RENT_COPPER}c a season for your share. "
                "Do you want the bed?"
            )
            _confirm(f"Rent the bed? ({fee}c)" if fee else "Rent the bed?", _rent)

        def _pay() -> None:
            ok, msg = plot.pay_rent(self.profile.currency, now)
            if ok:
                _say("Much obliged. The bed's yours for the season.")
                self.inventory_ui.refresh_currency()
                self.persist()
            self.set_toast(msg, 3.0)

        def _give_back() -> None:
            plot.surrender()
            _say("Fair enough. Someone else can have a turn with it. Ask if you want it again.")
            self.persist()

        def _return() -> None:
            growing = any(not bed.empty for bed in plot.beds)
            _say("Handing it back? " + ("Whatever's growing stays in the ground." if growing else "No hard feelings."))
            _confirm("Return the plot?", _give_back)

        if not plot.unlocked:
            return [NpcMenuOption("Ask about the garden", _ask, ROW_COLOR_ACTION, TXT_COLOR_LIGHT)]
        rows = []
        if plot.rent_due(now):
            rows.append(NpcMenuOption(f"Pay garden rent ({SEASON_RENT_COPPER}c)", _pay, ROW_COLOR_ACTION, TXT_COLOR_GOLD))
        rows.append(NpcMenuOption("Return the plot", _return, ROW_COLOR_ALT, TXT_COLOR_LIGHT))
        return rows

    def _pond_menu_options(self, npc) -> list[NpcMenuOption]:
        """Bramwell's pond rows: ask for it, or pay a due season and hand it back."""
        pond = self.profile.pond
        now = self.world_history.calendar.total_hours

        def _say(line: str) -> None:
            self.mmo.push_dialogue(npc.name, "Tavern", line, rgb=(255, 228, 152))

        def _confirm(title: str, yes) -> None:
            self.npc_menu_ui.open_menu(
                title,
                [
                    NpcMenuOption("Yes", yes, ROW_COLOR_ACTION, TXT_COLOR_GOLD),
                    NpcMenuOption("No", lambda: _say("No harm done."), ROW_COLOR_LEAVE, TXT_COLOR_LIGHT),
                ],
                target=npc,
            )

        def _rent() -> None:
            ok, msg = pond.agree(now, self.profile.currency)
            if ok:
                _say("It's yours. Mind the lilies.")
                self.inventory_ui.refresh_currency()
                self.persist()
            self.set_toast(msg, 3.0)

        def _ask() -> None:
            fee = pond.entry_fee(now)
            terms = f"{fee}c now for this season" if fee else "This season's on me"
            _say(
                f"There's a stone pond west of the inn. Put two or more sorts of fish in and see what comes of it. "
                f"{terms}, then {SEASON_RENT_COPPER}c a season. Do you want it?"
            )
            _confirm(f"Rent the pond? ({fee}c)" if fee else "Rent the pond?", _rent)

        def _pay() -> None:
            ok, msg = pond.pay_rent(self.profile.currency, now)
            if ok:
                _say("Much obliged. The pond's yours for the season.")
                self.inventory_ui.refresh_currency()
                self.persist()
            self.set_toast(msg, 3.0)

        def _give_back() -> None:
            pond.surrender()
            _say("Fair enough. Ask if you want it again.")
            self.persist()

        def _return() -> None:
            _say("Handing it back? " + ("No hard feelings." if pond.empty else "Whatever's swimming in it stays."))
            _confirm("Return the pond?", _give_back)

        if not pond.unlocked:
            return [NpcMenuOption("Ask about the fish pond", _ask, ROW_COLOR_ACTION, TXT_COLOR_LIGHT)]
        rows = []
        if pond.rent_due(now):
            rows.append(NpcMenuOption(f"Pay pond rent ({SEASON_RENT_COPPER}c)", _pay, ROW_COLOR_ACTION, TXT_COLOR_GOLD))
        rows.append(NpcMenuOption("Return the pond", _return, ROW_COLOR_ALT, TXT_COLOR_LIGHT))
        return rows

    def _handle_herb_button(self) -> bool:
        node = find_nearby_herb(self.player.x, self.player.z, self.world_data.herb_nodes, include_depleted=False)
        if node is None:
            return False
        from assets.items.tool_catalog import equipped_tool_tier
        from assets.professions.herbalism import can_gather_herb

        sickle_tier = equipped_tool_tier(self.profile.inventory, "sickle")
        ok_herb, msg_herb = can_gather_herb(node, sickle_tier)
        if not ok_herb:
            self.set_toast(msg_herb, 2.6)
            return True
        shiny_bonus = self.profile.emergence.herb_shiny_bonus(node.biome)
        res = gather_herb_node(node, self.profile, shiny_bonus=shiny_bonus)
        self._stash_ingredient(res.spec.id, res.is_shiny)
        if node.biome == "savannah":
            self._gain_standing("hearthwind", 1, "gathered on the savannah")
        prog_q, done_notices = self.quest_log.record_gather(
            "herb",
            item_id=getattr(res.spec, "species_id", None),
            item_name=res.spec.name,
            biome_id=node.biome,
            amount=1,
        )
        if prog_q:
            self._refresh_quest_log_ui()
        self.persist()
        shiny_tag = " *SHINY*" if res.is_shiny else ""
        new_tag = " [NEW!]" if res.is_new_species else (" [RECORD!]" if res.is_new_record else "")
        lv_tag = f"  LEVEL UP! Herbalism Lv.{res.new_level}" if res.leveled_up else ""
        notice_tag = f"  [Quest Complete: {done_notices[0].title}!]" if done_notices else ""
        self.mmo.push_system(
            f"Gathered {res.spec.name}{shiny_tag} ({res.weight_g:.1f}g) +{res.xp_gained} XP{new_tag}{lv_tag}{notice_tag}",
            rgb=(156, 232, 152),
        )
        return True

    def _handle_attack_button(self) -> None:
        """Swing the explorer's currently equipped weapon at enemies in front."""
        if self.player_effects.is_stopped:
            self.set_toast("Frozen in time by Archmage's Stop!", 2.0)
            return
        if not self.combat.has_weapon_equipped and not self.player_effects.is_morphed:
            self.set_toast("No weapon equipped! Double-click a weapon in your inventory [I] to equip it.", 2.6)
            return
        if self.fishing.is_active:
            self.fishing.cancel()
        if self.mining.is_active:
            self.mining.cancel()

        self.player.clear_emote()
        cur_biome = dominant_biome(self.player.x, self.player.z) if self.current_zone == "overworld" else self.active_dungeon_theme
        events = self.combat.try_attack(
            self.player.x,
            self.player.y,
            self.player.z,
            self.player.facing_deg,
            self.active_monsters,
            biome_id=cur_biome,
            player_effects=self.player_effects,
            tomb_dungeon=(self.tomb_dungeon if self.current_zone == "tomb" else None),
            current_room_id=(self.tomb_scene.current_room_id if self.current_zone == "tomb" else None),
            world=self.active_world,
            inventory=self.profile.inventory,
            tavern_data=(self.tavern_data if self.current_zone == "tavern" else None),
        )
        self._process_player_combat_events(events)

    def _handle_staff_charge_cast(self) -> None:
        """Cast the equipped staff, wand or mace's bound spell on the clicked target (Ctrl + LMB)."""
        if self.player_effects.is_stopped:
            self.set_toast("Frozen in time by Archmage's Stop!", 2.0)
            return
        if not self.combat.has_weapon_equipped:
            return
        if self.fishing.is_active:
            self.fishing.cancel()
        if self.mining.is_active:
            self.mining.cancel()

        if self._equipped_staff_spell_id() == "wizard_portal":
            reason = self.portal_blocked_reason()
            if reason is not None:
                self.mmo.push_combat(f"Wizard's Portal fizzles — {reason}", rgb=(255, 168, 106))
                return

        self.player.clear_emote()
        active_sp = self.combat.weapon.get_active_spell() if hasattr(self.combat.weapon, "get_active_spell") else None
        if active_sp is not None and str(getattr(active_sp, "target_type", "")).lower() == "ground":
            target = self._pick_ground_spell_target()
        else:
            target = self._pick_staff_spell_target()
        cur_biome = dominant_biome(self.player.x, self.player.z) if self.current_zone == "overworld" else self.active_dungeon_theme
        events = self.combat.try_cast_staff_spell(
            self.player.x,
            self.player.y,
            self.player.z,
            self.player.facing_deg,
            self.active_monsters,
            target=target,
            biome_id=cur_biome,
            player_effects=self.player_effects,
            tomb_dungeon=(self.tomb_dungeon if self.current_zone == "tomb" else None),
            current_room_id=(self.tomb_scene.current_room_id if self.current_zone == "tomb" else None),
            world=self.active_world,
            inventory=self.profile.inventory,
            tavern_data=(self.tavern_data if self.current_zone == "tavern" else None),
        )
        self._process_player_combat_events(events)
        self._sync_staff_charge_cursor()

    def _read_spell_page(self, slot_idx: int, spell_id: str) -> None:
        book = self.profile.spellbook
        if book.knows(spell_id):  # refuse before the page is used up
            self.set_toast("You already know this spell - sell the spare page.", 2.6)
            return
        ok, _msg, consumed = self.profile.inventory.consume_slot(slot_idx)
        if not ok or consumed is None:
            return
        learned, msg = book.learn(spell_id)
        if learned:
            self.profile.action_bar.add_first_empty(spell_key(spell_id))
        self.set_toast(f"{msg} Open your spellbook with L.", 3.4)
        self.mmo.push_combat(msg, rgb=(152, 226, 255))
        self.inventory_ui.refresh()
        self.persist()

    def _use_action_slot(self, slot: int, *, clicked: bool = False) -> None:
        """Use whatever sits in action bar `slot`; an empty slot or a used-up item does nothing."""
        key = self.profile.action_bar.slots[slot]
        if not key or self.combat.is_ko or self.modals.blocks_movement():
            return
        if self._pending_spell_target is not None:
            self._cancel_spell_targeting()
        if key.startswith(SPELL):
            self._cast_learned(key[len(SPELL):], clicked=clicked)
            return
        item_id = key.partition(":")[2]
        for idx, item in enumerate(self.profile.inventory.active_bag.slots):
            if item is not None and item.item_id == item_id:
                self._on_inventory_consume(idx)
                return

    def _action_bar_covered(self) -> bool:
        """True while the pointer is over a window that lies in front of the action bar."""
        return bool(
            self.inventory_ui.is_pointer_over()
            or self.mercenary_inv_ui.is_pointer_over()
            or self.modals.is_pointer_over_window()
        )

    def _aim_action_slot(self) -> bool:
        """Right-click on a spell in the action bar: pick its target as Ctrl does with a staff.

        True when the click landed on a spell slot, whether or not the spell is ready.
        """
        slot = self.spell_bar_ui.slot_at(float(mouse.x), float(mouse.y))
        key = self.profile.action_bar.slots[slot] if slot is not None else ""
        if not key.startswith(SPELL):
            return False
        entry = self.profile.spellbook.entry(key[len(SPELL):])
        if entry is None or self.combat.is_ko or self.show_help or self.modals.blocks_movement():
            return True
        from assets.magic import SPELL_CATALOG

        spell = SPELL_CATALOG[entry.spell_id]
        problem = self.combat.learned_spell_problem(entry)
        if problem:
            self._cancel_spell_targeting(toast=problem)
            return True
        self._begin_spell_targeting(
            PendingSpellTarget(
                source_kind="action_bar",
                slot_idx=None,
                spell_id=str(spell.id),
                spell_name=str(spell.name),
                item_name="your Spellbook",
                cast_range=float(getattr(spell, "cast_range", 16.0) or 16.0),
            )
        )
        return True

    def _cast_learned(self, spell_id: str, *, clicked: bool = False, aimed: bool = False) -> None:
        """Cast a spell from the action bar at whatever is under the pointer.

        A `clicked` slot has no target under the pointer: helpful spells land on the player and
        hostile ones pick the nearest foe in front. An `aimed` cast takes only what was clicked.
        With nothing targeted, Dispel falls on the player only if there is an affliction to remove.
        """
        entry = self.profile.spellbook.entry(spell_id)
        if entry is None:
            return
        if self.player_effects.is_stopped:
            self.set_toast("Frozen in time by Archmage's Stop!", 2.0)
            return
        if self.player_effects.cannot_cast_spells:
            msg = (
                "Cannot cast spells while morphed! Right-click your Morph icon to revert."
                if self.player_effects.is_morphed
                else "Silenced! You cannot cast spells."
            )
            self.set_toast(msg, 2.2)
            return
        from assets.magic import SPELL_CATALOG

        spell = SPELL_CATALOG[entry.spell_id]
        if spell.effect_type == "summon" and self.is_indoor_safe_zone:
            self.set_toast("Cannot summon creatures inside a peaceful sanctuary!", 2.6)
            return
        if self.fishing.is_active:
            self.fishing.cancel()
        if self.mining.is_active:
            self.mining.cancel()
        self.player.clear_emote()

        if str(getattr(spell, "target_type", "")).lower() == "ground":
            if clicked and not aimed:
                from assets.monsters.base import pick_companion_spawn_pos
                from core.spell_targeting import GroundTarget

                sx, sz = pick_companion_spawn_pos(
                    self.player.x,
                    self.player.z,
                    self.player.facing_deg,
                    self.active_monsters,
                    world=self.active_world,
                    base_dist=2.4,
                )
                sy = float(self.active_world.sample_ground(sx, sz)[0]) if self.active_world is not None else self.player.y
                target = GroundTarget(sx, sy, sz)
            else:
                target = self._pick_ground_spell_target()
        elif aimed:
            target = self._pick_staff_spell_target()
        elif spell.effect_type == "dispel":
            target = None if clicked else self._pick_staff_spell_target()
            if target is None:
                if not self.player_effects.has_cleansable():
                    self.set_toast("Nothing to dispel - aim it at a foe or friend.", 2.6)
                    return
                target = "player"
        elif spell.target_type in ("self", "all_allies") or (clicked and spell.target_type != "enemy"):
            target = "player"
        elif clicked:
            target = self._nearest_foe_for(spell)
        else:
            target = self._pick_staff_spell_target()
            if target is None and spell.is_restorative:
                target = "player"
        cur_biome = dominant_biome(self.player.x, self.player.z) if self.current_zone == "overworld" else self.active_dungeon_theme
        events = self.combat.cast_learned_spell(
            entry,
            self.player.x,
            self.player.y,
            self.player.z,
            self.player.facing_deg,
            self.active_monsters,
            target=target,
            biome_id=cur_biome,
            player_effects=self.player_effects,
            world=self.active_world,
            inventory=self.profile.inventory,
            tavern_data=(self.tavern_data if self.current_zone == "tavern" else None),
        )
        self._process_player_combat_events(events)
        self.persist()

    def _nearest_foe_for(self, spell) -> object | None:
        from core.spell_targeting import is_valid_staff_spell_target

        pos = (self.player.x, self.player.y, self.player.z)
        foes = sorted(
            (m for m in self.active_monsters if m.alive and not m.removed and not m.is_player_ally),
            key=lambda m: (m.x - self.player.x) ** 2 + (m.z - self.player.z) ** 2,
        )
        for foe in foes:
            if is_valid_staff_spell_target(spell, foe, player_pos=pos, facing_deg=self.player.facing_deg)[0]:
                return foe
        return None

    def toggle_spellbook(self) -> None:
        if self.spellbook_ui.is_open:
            self.spellbook_ui.close()
            return
        self._close_all_windows()
        self.profile.action_bar.hidden = False  # opening the book brings a closed action bar back
        self.spellbook_ui.open(self.profile.spellbook, self.player_stats.magic, self.profile.action_bar)

    def _process_player_combat_events(self, events) -> None:
        """Dispatch visual effects, logs, toasts, XP, quests, and UI sync for player combat/cast events."""
        if self.combat.last_unwind_result is not None:
            uw_res = self.combat.last_unwind_result
            self.combat.last_unwind_result = None
            self._apply_unwind_result(uw_res)
        self.combat_vis.trigger_events(events)
        for ev in events:
            if ev.kind == "portal":
                self._begin_portal_teleport()
            elif ev.kind == "blink":
                self.player.blink_to(ev.x, ev.z)
            elif ev.kind == "leap":
                self.player.start_leap(ev.x, ev.z)
            if ev.kind in ("cast", "ranged_shot", "nova", "unwind", "portal", "debuff", "summon", "smite", "blink", "leap") and ev.message:
                self.mmo.push_combat(ev.message, rgb=(226, 214, 178) if ev.kind == "ranged_shot" else (138, 224, 255))
                self._sync_character_stats()
                self.player_aura_vis.update(
                    self.player_effects,
                    self.player.x,
                    self.player.y,
                    self.player.z,
                    self.elapsed,
                    visible=(not self.catch_book.is_open and not self.full_map.is_open),
                )
                if self.inventory_ui.is_open:
                    self.inventory_ui.refresh()
                if ev.kind == "ranged_shot":
                    self.persist()
            elif ev.kind == "hit" and ev.message:
                self.mmo.push_combat(ev.message, rgb=(255, 214, 134))
                from assets.monsters.mercenary import is_fiend_or_alien_monster

                if is_fiend_or_alien_monster(ev.target_name):
                    self._maybe_mercenary_remark("spot_fiend_alien", chance=0.32, cooldown_s=20.0)
            elif ev.kind == "alert" and ev.message:
                self.mmo.push_combat(ev.message, rgb=(255, 168, 106))
                if "fizzles" not in ev.message.lower():
                    self.set_toast(ev.message, 3.0)
            elif ev.kind == "miss" and ev.message:
                self.mmo.push_combat(ev.message, rgb=(168, 236, 255))
            elif ev.kind == "kill" and ev.message:
                self.mmo.push_combat(ev.message, rgb=(142, 242, 168))
                cur_b = (
                    dominant_biome(self.player.x, self.player.z)
                    if self.current_zone == "overworld"
                    else ("cinderstead" if self.current_zone == "cinder_city" else self.active_dungeon_theme)
                )
                bonus_c = 0
                prog_q = []
                done_notices = []
                if ev.target_name not in ("Metal Loot Chest", "Locked Loot Chest"):
                    self._award_monster_kill_xp(ev)
                    if cur_b in ("farshore", "savannah"):
                        self._gain_standing("hearthwind", 1, "hunted the savannah")
                    bonus_c = self.profile.emergence.bonus_copper_for_biome(cur_b)
                    if bonus_c > 0:
                        self.profile.currency.add(bonus_c)
                        self.inventory_ui.refresh_currency()
                        self.mmo.push_combat(f"World Pulse Bounty: +{bonus_c}c!", rgb=(255, 224, 134))
                    prog_q, done_notices = self.quest_log.record_monster_defeat(
                        getattr(ev, "monster_species_id", None),
                        species_name=ev.target_name,
                        biome_id="cinder_city" if self.current_zone == "cinder_city" else cur_b,
                        amount=1,
                    )
                    if prog_q:
                        self._refresh_quest_log_ui()
                    if done_notices:
                        q = done_notices[0]
                        self.set_toast(f"Quest Complete: {q.title}! {story_quests.turn_in_verb(self.quest_log, q)} {q.turn_in_label} to turn in.", 3.6)
                else:
                    self._maybe_mercenary_remark("loot_chest", chance=0.50, cooldown_s=10.0)
                if ev.target_name == "Yeti Stalker":
                    self.world_history.record(
                        "You slew the rare Yeti Stalker in the remote ridges of Alpine Peaks.",
                        category="combat",
                    )
                    self.profile.emergence.record_event("A brave explorer slew the rare Yeti Stalker in Alpine Peaks")
                    self._note_mail_deed("dungeon_boss", "the rare Yeti Stalker", "alpine")
                    self.set_toast("Rare Encounter Defeated: Yeti Stalker! Recorded in the Chronicle.", 4.2)
                    self.persist()
                elif getattr(ev, "monster_species_id", None) in TOMB_BOSS_SPECIES:
                    where = self.tomb_dungeon.display_name if self.tomb_dungeon is not None else "the depths"
                    self.world_history.record(f"You slew {ev.target_name} in {where}.", category="combat")
                    self.profile.emergence.record_event(f"A brave explorer slew {ev.target_name} in {where}")
                    self._note_mail_deed("dungeon_boss", ev.target_name, cur_b)
                    self.set_toast(f"{ev.target_name} has fallen! Recorded in the Chronicle.", 4.2)
                    if ev.monster_species_id == far_shore.CHART_HOLDER_SPECIES:
                        self._claim_sea_chart()
                    self.persist()
                elif ev.target_name == "The Arch-Tesseract":
                    from assets.items.catalog import make_inventory_item

                    self.world_history.record(
                        "You shattered The Arch-Tesseract in the depths of the Astral Realm.",
                        category="combat",
                    )
                    self.profile.emergence.record_event("A brave explorer shattered The Arch-Tesseract in the Astral Realm")
                    self._note_mail_deed("dungeon_boss", "The Arch-Tesseract", "crownwatch")
                    relic = make_inventory_item("fragment_of_a_dead_star")
                    slot_i = self.profile.inventory.add_item(relic)
                    if slot_i is not None:
                        self.inventory_ui.refresh()
                        self.set_toast("The Arch-Tesseract shattered! Obtained Fragment of a Dead Star & recorded in Chronicle.", 4.8)
                    else:
                        self.set_toast("The Arch-Tesseract shattered! Recorded in the Chronicle (pack full).", 4.2)
                    self.persist()
                elif any(
                    k in ev.message
                    for k in (
                        "Ogre",
                        "Orc",
                        "Pirate",
                        "Zombie",
                        "Barnacled Hulk",
                        "Sea Hag",
                        "Petrified Golem",
                        "Dread Skull",
                        "Banner Shaman",
                        "Keep Sapper",
                        "Hierophant",
                        "Chapel Guardian",
                        "Candelabra Wraith",
                        "Sconce Crawler",
                        "Overseer",
                        "Tesseract",
                        "Machine Elf",
                        "Snow Wolf",
                        "Forestman",
                    )
                ):
                    self.profile.emergence.record_event(f"You {ev.message.lower()}")
                if bonus_c > 0 or prog_q or done_notices:
                    self.persist()

    def _resolve_interaction(self, *, include_professions: bool = True):
        cache_key = (
            self.elapsed,
            self.current_zone,
            round(self.player.x, 3),
            round(self.player.y, 3),
            round(self.player.z, 3),
            round(self.player.facing_deg, 2),
        )
        cached = getattr(self, "_interaction_frame_cache", None)
        if cached is not None and cached[0] == cache_key:
            full_ix = cached[1]
        else:
            from world.flats_data import TIDE

            full_ix = resolve_contextual_interaction(
                garden=self.profile.garden,
                pond=self.profile.pond,
                inn_stations=self.profile.emergence.inn_stations,
                frontier_outposts=self.profile.emergence.frontier_outposts,
                mailbox=self.profile.emergence.mailbox,
                daily_forage=self.profile.emergence.daily_forage,
                rain_soak=getattr(self.profile.emergence.weather_fronts, "rain_soak", None),
                tide_level=float(TIDE.level),
                calendar_day_stamp=(int(self.world_history.calendar.year) * 100 + int(self.world_history.calendar.day)),
                now_hours=self.world_history.calendar.total_hours,
                zone=self.current_zone,
                px=self.player.x,
                py=self.player.y,
                pz=self.player.z,
                facing_deg=self.player.facing_deg,
                world_data=self.world_data,
                tomb_active_world=(self._tomb_scene.active_world if self._tomb_scene is not None else None),
                tomb_dungeon=self.tomb_dungeon,
                active_dungeon_theme=self.active_dungeon_theme,
                active_deposits=self.active_deposits,
                tavern_data=self.tavern_data,
                library_data=self.library_data,
                temple_data=self.temple_data,
                auction_hall_data=self.auction_hall_data,
                shop_hall_data=self.shop_hall_data.get(self.current_zone),
                fortress_data=self.fortress_data,
                bell_shrine_data=self.bell_shrine_data,
                castle_data=self.castle_data,
                cinder_city_data=self.cinder_city_data,
                active_mercenary=self.active_mercenary,
                active_monsters=self.active_monsters,
                include_professions=True,
                story_sites=self._story_sites,
            )
            self._interaction_frame_cache = (cache_key, full_ix)
        if not include_professions and full_ix is not None and full_ix.kind in ("mine", "herb", "fish"):
            return None
        return full_ix

    # ------------------------------------------------------------------------------------------
    # Story quest chain (core/story_quests.py)
    # ------------------------------------------------------------------------------------------
    def _story_site_position(self, site: str) -> tuple[float, float, float] | None:
        """Where `site` stands in the current zone, or None if it is somewhere else (or still guarded)."""
        where = story_quests.SITES[site]
        if where.zone == "overworld":
            if self.current_zone != "overworld":
                return None
            x, z = where.pos
            return x, float(self.world_data.sample_ground(x, z)[0]), z
        if where.zone == "tavern":
            if self.current_zone != "tavern" or self.player.y < 2.2:
                return None
            td = self.tavern_data
            doors = {d.room_number: d for d in td.doors}
            room = story_quests.pick_guest_room(td.rooms, td.doors, (td.owned_room_number, td.rented_room_number))
            doors[room.room_number].is_locked = False
            return (room.min_x + room.max_x) * 0.5, self.tavern_data.floor2_y, (room.min_z + room.max_z) * 0.5
        # A dungeon item lies in that dungeon's sanctum once its guardians are dead or begging for mercy.
        if self.current_zone != "tomb" or self.active_dungeon_theme != where.theme or self._tomb_scene is None:
            return None
        spec = self._tomb_scene.active_spec
        if spec.archetype != "sun_sanctum":
            return None
        if any(
            m.alive and not m.is_player_ally and not isinstance(m, LootChest)
            and not (getattr(m, "kneels_for_mercy", False) and m.is_fleeing_combat)
            for m in spec.monsters
        ):
            return None
        room_world = self._tomb_scene.active_world
        for x, z in ((0.0, -2.8), (0.0, 2.8), (-2.8, 0.0), (2.8, 0.0), (-2.8, -2.8), (2.8, 2.8)):
            rx, rz = room_world.resolve_collisions(x, z)
            if abs(rx - x) < 0.05 and abs(rz - z) < 0.05 and not room_world.is_near_return_portal(x, z):
                return x, float(room_world.sample_ground(x, z)[0]), z
        return 0.0, 0.0, 0.0

    def _update_story_props(self) -> None:
        """Keep the story pickups in the world in step with the quest log, pack, stash and zone."""
        wanted: dict[str, tuple[float, float, float]] = {}
        for site in story_quests.available_sites(self.quest_log, self.profile.inventory, self.profile.inn_stash):
            pos = self._story_site_position(site)
            if pos is not None:
                wanted[site] = pos
        for site in list(self._story_props):
            if self._story_props[site][1:] != wanted.get(site):
                destroy(self._story_props.pop(site)[0])
        for site, pos in wanted.items():
            if site not in self._story_props:
                prop = build_story_prop(story_quests.SITES[site].prop, story_quests.SITES[site].rgb)
                prop.position = pos
                self._story_props[site] = (prop, *pos)
            glint = self._story_props[site][0].glint
            glint.y = 0.85 + math.sin(self.elapsed * 2.6) * 0.09
            glint.rotation_y = (self.elapsed * 90.0) % 360.0
        self._story_sites = [(site, *pos, story_quests.SITES[site].label) for site, pos in wanted.items()]

    def _after_story_change(self) -> None:
        self.persist()
        self.inventory_ui.refresh()
        self.inventory_ui.refresh_currency()
        self._refresh_quest_log_ui()
        self._update_story_props()

    def _use_story_site(self, site: str) -> None:
        ok, msg, note = story_quests.use_site(site, self.quest_log, self.profile.inventory, self.profile.inn_stash)
        if msg:
            self.set_toast(msg, 2.8)
        if not ok:
            return
        self._after_story_change()
        if note is not None:
            self._show_story_note(note)

    def _read_pack_item(self, slot_idx: int) -> bool:
        """Right-click on a letter or note in the pack opens it full size."""
        item = self.profile.inventory.active_bag.get(slot_idx)
        page = readable_page(item.item_id) if item is not None else None
        if page is None:
            return False
        self.letter_ui.open(*page)
        return True

    def _open_story_business(self, npc) -> bool:
        """Show `npc`'s story window if they have one; "Talk" then runs their normal `[F]` action."""
        npc_id = getattr(npc, "npc_id", "")
        if not npc_id or npc_id == self._story_skip_npc:
            return False
        note = story_quests.npc_note(self.quest_log, self.profile.inventory, self.profile.inn_stash, npc_id)
        if note is None:
            return False

        def _just_talk() -> None:
            self._story_skip_npc = npc_id
            try:
                self._handle_contextual_action()
            finally:
                self._story_skip_npc = ""

        self._show_story_note(note, npc_id=npc_id, on_talk=_just_talk)
        return True

    def _show_story_note(self, note, *, npc_id: str = "", on_talk=None) -> None:
        def _primary() -> None:
            if note.action == "accept":
                if story_quests.accept(self.quest_log, note.quest_id):
                    self.set_toast(f"Quest accepted: {note.title}", 2.8)
                    self._after_story_change()
            elif note.action == "turn_in":
                self._turn_in_story(note.quest_id, npc_id)
            elif note.action == "trade":
                ok, msg = story_quests.trade(note.quest_id, self.quest_log, self.profile.inventory, npc_id)
                if ok:
                    self.set_toast(msg, 3.0)
                    self._after_story_change()
            elif note.action == "step":
                self._record_story_step(f"talk:{npc_id}")

        self.story_note_ui.open(
            note.title,
            note.body,
            action=note.action,
            summary=note.summary,
            on_primary=_primary,
            secondary_label=("Read Notes" if npc_id == story_quests.TABLE_ID else "Talk") if on_talk is not None else "",
            on_secondary=on_talk,
        )

    def _record_story_step(self, step: str) -> None:
        progressed, msg = story_quests.record_step(self.quest_log, step)
        if msg:
            self.set_toast(msg, 3.6)
        if progressed:
            self._after_story_change()

    def _turn_in_story(self, quest_id: str, npc_id: str) -> None:
        ok, msg, xp = story_quests.turn_in(quest_id, self.quest_log, self.profile.inventory, self.profile.currency)
        self.set_toast(msg, 3.6)
        if not ok:
            return
        self.mmo.push_combat(msg, rgb=(246, 206, 108))
        self._award_experience(xp, persist=False)
        self._after_story_change()
        follow = story_quests.next_spec(self.quest_log)
        if follow is not None and follow.giver_npc == npc_id:
            self._show_story_note(story_quests.offer_note(follow))

    def _try_deliver_quest_to_npc(
        self,
        npc,
        channel_label: str,
        *,
        rgb: tuple[int, int, int] = (216, 232, 255),
        line_prefix: str = "Ah, thank you for bringing",
    ) -> str | None:
        """Record any matching courier/delivery quest for `npc` and emit dialogue + toast if delivered."""
        npc_id = getattr(npc, "npc_id", "")
        if not npc_id:
            return None
        prog_q, done_msgs = self.quest_log.record_delivery(npc_id, npc.name)
        if prog_q:
            self._refresh_quest_log_ui()
        if not done_msgs:
            return None
        notice = done_msgs[0]
        line = f"{line_prefix} {notice.giver}'s '{notice.title}'!"
        npc.chat_text = line
        npc.chat_until = self.elapsed + 5.5
        self.mmo.push_dialogue(npc.name, channel_label, line, rgb=rgb)
        self.persist()
        self.set_toast(f"Delivered '{notice.title}' to {npc.name}! Return to {notice.turn_in_label} to turn in.", 4.2)
        return line

    def _handle_locked_chest_interaction(self, chest: LootChest) -> None:
        """Execute `[F]` on a nearby locked `LootChest` (Vex 75% lockpick or trap spring)."""
        outcome, evs = self.combat.try_open_locked_chest(
            chest,
            mercenary=self.active_mercenary,
            px=self.player.x,
            py=self.player.y,
            pz=self.player.z,
            monsters=self.active_monsters,
            world=self.active_world,
            player_effects=self.player_effects,
        )
        self.combat_vis.trigger_events(evs)
        toast_shown = False
        for ev in evs:
            if ev.kind == "kill" and ev.message:
                self.mmo.push_combat(ev.message, rgb=(142, 242, 168))
                self.set_toast(ev.message, 3.8)
                toast_shown = True
            elif ev.kind == "alert" and ev.message:
                self.mmo.push_combat(ev.message, rgb=(255, 168, 106))
                if not toast_shown and ev.monster_species_id != "merc_hedge_mage" and "fizzles" not in ev.message.lower():
                    self.set_toast(ev.message, 3.4)
                    toast_shown = True
            elif ev.kind == "debuff" and ev.message:
                self.mmo.push_combat(ev.message, rgb=(246, 206, 108))
            elif ev.kind == "nova" and ev.message:
                self.mmo.push_combat(ev.message, rgb=(222, 134, 255))
            elif ev.kind == "hit" and ev.message:
                self.mmo.push_combat(ev.message, rgb=(168, 224, 255))
            elif ev.kind == "player_hurt" and ev.message:
                self.mmo.push_combat(ev.message, rgb=(255, 132, 118))
            elif ev.kind == "player_ko":
                self._ensure_ko_ui().text = self.combat.ko_summary or f"Knocked out by {ev.target_name}!"
                self.ko_root.enabled = False  # shown by `_update_ko_sequence` once the collapse finishes
                self.mmo.push_combat(ev.message, rgb=(255, 96, 88))
            elif ev.kind == "merc_died":
                if self.mercenary_inv_ui.visible:
                    self.toggle_mercenary_inventory()
                self._on_merc_fallen(self.active_mercenary)
                self.mmo.push_combat(ev.message, rgb=(255, 96, 88))
                self.set_toast(ev.message, 4.5)
                toast_shown = True

        if outcome == "unlocked":
            self._maybe_mercenary_remark("lockpick_success", chance=0.92, cooldown_s=4.0, ignore_cooldown=True)
        elif outcome == "trap_sprung":
            self._maybe_mercenary_remark("lockpick_fail", chance=0.95, cooldown_s=4.0, ignore_cooldown=True)
        elif outcome == "no_lockpicker":
            self._maybe_mercenary_remark("locked_chest_blocked", chance=0.80, cooldown_s=8.0)

    def _handle_contextual_action(self) -> None:
        """Execute [F] contextually using the unified engine-agnostic interaction resolver."""
        if self.player_effects.is_stopped:
            self.set_toast("Frozen in time by Archmage's Stop!", 2.0)
            return
        if self.fishing.is_active:
            self._handle_fish_button()
            return
        if self.mining.is_active:
            self._handle_mine_button()
            return

        near_drop = self.combat.find_nearest_ground_item(self.player.x, self.player.z)
        if near_drop is not None:
            from assets.items import parse_item_rarity

            ok, msg = self.combat.pickup_ground_item(near_drop, self.profile.inventory)
            if ok:
                rar = parse_item_rarity(getattr(near_drop.item, "rarity", "common"))
                self.inventory_ui.refresh()
                self.persist()
                self.mmo.push_combat(msg, rgb=rar.color_rgb)  # chat only, no toast
            else:
                self.set_toast(msg, 2.8)
            return

        ix = self._resolve_interaction(include_professions=True)
        if ix is None:
            if self.current_zone == "overworld" and not self.modals.blocks_movement():
                near_exp = find_nearby_explorer(self.player.x, self.player.z, self.mmo.players, radius=EXPLORER_INTERACT_RADIUS)
                if near_exp is not None:
                    near_exp.interact_hold_until = self.mmo.elapsed + 12.0
                    self.explorer_menu_ui.open(near_exp)
            return

        k = ix.kind
        if k == "story_site":
            self._use_story_site(ix.target)
            return
        if k in STORY_NPC_KINDS and self._open_story_business(ix.target):
            return
        if k == "fortress_notes" and self._open_story_business(SimpleNamespace(npc_id=story_quests.TABLE_ID)):
            return
        if k == "tomb_return":
            self.tomb_dungeon.room_history.clear()
            self._transition_tomb_room(0, entry_dir="S")
            self.set_toast("Return Portal activated — warped back to Room 01 (Sunlit Vestibule)!", 3.2)
        elif k == "tomb_exit":
            self.exit_tomb()
        elif k == "tomb_door":
            direction, target_id = ix.target
            cur_rid = self.tomb_scene.current_room_id
            if not self.tomb_dungeon.is_door_blocked(cur_rid, direction):
                self.tomb_dungeon.record_room_transition(cur_rid, direction, target_id)
                self._transition_tomb_room(target_id, entry_dir=DIR_OPPOSITE[direction])
        elif k == "tomb_door_blocked":
            pass
        elif k == "locked_chest":
            self._handle_locked_chest_interaction(ix.target)
        elif k == "tomb_interactive":
            res = self.tomb_dungeon.activate_room_interactive(
                self.tomb_scene.current_room_id,
                ix.target,
                player_max_hp=self.combat.max_hp,
            )
            heal_amt = int(res.get("heal", 0))
            if heal_amt > 0 and self.combat.hp > 0:
                self.combat.hp = min(self.combat.max_hp, self.combat.hp + heal_amt)
            if res.get("opened_grates"):
                self.tomb_scene.open_grate_barriers(res["opened_grates"])
            msg = str(res.get("message", ""))
            if msg:
                self.set_toast(msg, 3.6)
                self.mmo.push_combat(msg, rgb=(176, 242, 255))
            self.tomb_minimap.refresh(self.tomb_dungeon, self.tomb_scene.current_room_id, facing_deg=self.player.facing_deg)
        elif k in INTERIOR_EXIT_KINDS:
            self.exit_interior()
        elif k == "tavern_door":
            near_door = ix.target
            was_locked = near_door.is_locked and not near_door.is_open
            now_open, reaction = self.tavern_data.toggle_door(near_door, sim_time=self.elapsed)
            if was_locked and not now_open:
                self.set_toast(f"{near_door.label} door is locked.", 3.0)
            else:
                state_lbl = "Opened" if now_open else "Closed"
                self.set_toast(f"{state_lbl} {near_door.label} door", 2.0)
            if reaction:
                guest = next((n for n in self.tavern_data.npcs if n.room_number == near_door.room_number), None)
                if guest is not None:
                    self.mmo.push_dialogue(guest.name, "Tavern", reaction, rgb=(248, 224, 168))
        elif k == "tavern_window":
            near_win = ix.target
            now_open = self.tavern_data.toggle_window_curtain(near_win)
            verb = "Opened" if now_open else "Drew"
            self.set_toast(f"{verb} Room {near_win.room_number} window curtains", 2.0)
        elif k == "tavern_bed":
            self._try_sleep_in_room(ix.target)
        elif k == "tavern_chest":
            self._try_open_room_chest(ix.target)
        elif k == "tavern_npc":
            near_npc = ix.target
            if near_npc.role == "innkeeper":
                def _talk_innkeeper(npc=near_npc) -> None:
                    line = self.tavern_data.talk_to_npc(
                        npc,
                        self.player.x,
                        self.player.z,
                        self.elapsed,
                        player_weapon_drawn=self.combat.is_weapon_visibly_drawn,
                    )
                    self.mmo.push_dialogue(
                        npc.name,
                        "Tavern",
                        line,
                        rgb=(255, 228, 152),
                    )

                inn_opts = [
                    NpcMenuOption("Talk", _talk_innkeeper, ROW_COLOR_TALK, TXT_COLOR_LIGHT),
                    NpcMenuOption(
                        "Rooms",
                        lambda: self.inn_lodging_ui.open(self.tavern_data, self.profile.currency),
                        ROW_COLOR_ACTION,
                        TXT_COLOR_GOLD,
                    ),
                    NpcMenuOption("Drink", self.start_tavern_bar, ROW_COLOR_ALT, TXT_COLOR_WARM),
                    NpcMenuOption(
                        "Play Cards",
                        lambda: self._start_card_match("innkeeper", near_npc.name, level=10),
                        ROW_COLOR_ACTION,
                        TXT_COLOR_GOLD,
                    ),
                ]
                inn_opts.extend(self._tournament_menu_options())
                fest_lbl = self.profile.emergence.festivals.ritual_label(self.world_history.calendar.year)
                if fest_lbl:
                    inn_opts.append(
                        NpcMenuOption(fest_lbl, self._perform_festival_ritual, ROW_COLOR_ACTION, TXT_COLOR_GOLD)
                    )
                st = self.profile.emergence.inn_stations
                st_lbl = f"Inn Stations ({len(st.unlocked)}/{len(INN_STATIONS)})"
                inn_opts.append(
                    NpcMenuOption(
                        st_lbl,
                        lambda n=near_npc: self._open_inn_stations_menu(n),
                        ROW_COLOR_ALT,
                        TXT_COLOR_GOLD,
                    )
                )
                inn_opts.extend(self._garden_menu_options(near_npc))
                inn_opts.extend(self._pond_menu_options(near_npc))
                inn_opts.append(
                    NpcMenuOption(
                        "Kitchen Contract",
                        lambda: self._open_holdings_ledger("kitchen", ("kitchen",)),
                        ROW_COLOR_ALT,
                        TXT_COLOR_GOLD,
                    )
                )
                self.npc_menu_ui.open_menu(
                    near_npc.name,
                    inn_opts,
                    target=near_npc,
                )
            else:
                def _talk_patron(p=near_npc) -> None:
                    line = self.tavern_data.talk_to_npc(
                        p,
                        self.player.x,
                        self.player.z,
                        self.elapsed,
                        player_weapon_drawn=self.combat.is_weapon_visibly_drawn,
                    )
                    is_econ = p.role == "visitor" and bool(getattr(p, "last_line_is_economy", False))
                    self.mmo.push_dialogue(
                        p.name,
                        "Tavern",
                        line,
                        rgb=None if is_econ else (255, 228, 152),
                        is_economy=is_econ,
                    )

                patron_opts = [NpcMenuOption("Talk", _talk_patron, ROW_COLOR_TALK, TXT_COLOR_LIGHT)]
                if near_npc.role == "tournament":
                    tourney = self.profile.emergence.card_tournament
                    if tourney.player_current_opponent() == near_npc.name:
                        patron_opts.insert(
                            0,
                            NpcMenuOption(
                                "Play Tournament Match",
                                self._start_tournament_match,
                                ROW_COLOR_ACTION,
                                TXT_COLOR_GOLD,
                            ),
                        )
                    patron_opts.append(
                        NpcMenuOption(
                            "Tournament Bracket",
                            self._show_tournament_status,
                            ROW_COLOR_ALT,
                            TXT_COLOR_LIGHT,
                        )
                    )
                else:
                    patron_opts.append(
                        NpcMenuOption(
                            "Play Cards",
                            lambda p=near_npc: self._start_card_match(f"tavern:{p.name}", p.name, level=14),
                            ROW_COLOR_ACTION,
                            TXT_COLOR_GOLD,
                        )
                    )
                self.npc_menu_ui.open_menu(
                    near_npc.name,
                    patron_opts,
                    target=near_npc,
                )
        elif k == "tavern_notice_board":
            self.notice_board_ui.open(self.profile.emergence, quest_log=self.quest_log)
            self._maybe_mercenary_remark("notice_board", chance=0.60, cooldown_s=8.0, ignore_cooldown=True)
        elif k == "tavern_dice":
            self.start_tavern_dice()
        elif k == "tavern_darts":
            self.start_tavern_darts()
        elif k == "library_chronicle":
            self.history_book_ui.open(
            self.world_history,
            self.profile.emergence.item_market,
            self.profile.emergence.guilds,
            self.profile.emergence.frontier_outposts,
        )
        elif k == "library_npc":
            near_lib_npc = ix.target
            if self._try_deliver_quest_to_npc(near_lib_npc, "Crownwatch Library", rgb=(216, 232, 255)) is None:
                line = self._npc_talk_line(near_lib_npc)
                near_lib_npc.chat_text = line
                near_lib_npc.chat_until = self.elapsed + 5.5
                self.mmo.push_dialogue(near_lib_npc.name, "Crownwatch Library", line, rgb=(216, 232, 255))
        elif k == "auction_hall_board":
            self._open_auction_house()
        elif k == "auction_hall_npc":
            npc = ix.target
            self._try_deliver_quest_to_npc(npc, "Crownwatch Auction House", rgb=(214, 226, 255))
            if npc.npc_id == AUCTIONEER_ID:
                self._open_auctioneer_menu(npc)
            elif not getattr(npc, "chat_text", "") or npc.chat_until < self.elapsed + 5.4:
                line = self._npc_talk_line(npc)
                npc.chat_text = line
                npc.chat_until = self.elapsed + 5.5
                self.mmo.push_dialogue(npc.name, "Crownwatch Auction House", line, rgb=(214, 226, 255))
        elif k == "shop_hall_npc":
            npc = ix.target
            self._try_deliver_quest_to_npc(npc, "Merchant Shop", rgb=(255, 224, 134))
            self._active_merchant = npc
            self.merchant_dialog_ui.open(npc.name, npc.title, shop_id=npc.shop_id, target=npc)
        elif k == "bank_teller":
            npc = ix.target
            self._try_deliver_quest_to_npc(npc, "Crownwatch Bank", rgb=(206, 238, 214))
            self._open_banker_menu(npc)
        elif k == "temple_cleric":
            near_cleric = ix.target
            self._try_deliver_quest_to_npc(
                near_cleric,
                "Crownwatch Temple",
                rgb=(214, 234, 255),
                line_prefix="Blessings upon you for delivering",
            )
            self.cleric_dialog_ui.open(title=near_cleric.name, target=near_cleric)
        elif k == "fortress_chest":
            self._open_fortress_chest()
        elif k == "fortress_notes":
            self._read_fortress_notes()
        elif k == "fortress_fence":
            self._approach_fence()
        elif k == "castle_npc":
            npc = ix.target
            delivered = self._try_deliver_quest_to_npc(npc, "Crownwatch Castle", rgb=(214, 228, 255))
            if npc.shop_id:
                self._active_merchant = npc
                self.merchant_dialog_ui.open(npc.name, npc.title, shop_id=npc.shop_id, target=npc)
            elif delivered is None:
                line = self._npc_talk_line(npc)
                npc.chat_text = line
                npc.chat_until = self.elapsed + 5.5
                self.mmo.push_dialogue(npc.name, "Crownwatch Castle", line, rgb=(214, 228, 255))
                crown = self.profile.emergence.frontier_outposts.crown
                if npc.npc_id.startswith("castle_envoy_"):
                    self._open_castle_court("court")
                elif npc.npc_id.startswith("castle_keeper_"):
                    self._open_castle_court("works" if npc.npc_id.endswith("_masons") else "services")
                elif npc.npc_id == "castle_captain_aldric" and crown.march is not None:
                    self._open_castle_court("defence")
        elif k == "castle_drink":
            self._order_castle_drink(ix.target)
        elif k == "castle_throne":
            self._open_castle_court()
        elif k == "castle_garden_out":
            self.exit_interior("castle")
            self.player.teleport(*self.world_data.royal_garden_entry())
            self.cam_rig.snap_to(self.player, yaw_deg=-90.0)
            self._sync_mercenary_to_active_zone()
        elif k == "castle_garden_in":
            from world.castle_wings import GARDEN_RETURN

            self.enter_interior("castle", spawn_override=GARDEN_RETURN)
        elif k == "castle_terrace_out":
            self.exit_interior("castle")
            self.player.teleport(*self.world_data.castle_terrace_entry())
            self.cam_rig.snap_to(self.player, yaw_deg=-40.0)  # the tavern behind, the village beyond
            self._sync_mercenary_to_active_zone()
            self.set_toast("The terrace of The Crown & Tankard", 2.4)
        elif k == "castle_terrace_in":
            from world.castle_data import TERRACE_RETURN

            self.enter_interior("castle", spawn_override=TERRACE_RETURN)
        elif k == "bell_shrine_ring":
            direction = self.bell_shrine_data.start_elevator(
                player=self.player,
                companions=self.active_monsters,
            )
            if direction is not None:
                if direction == "descending":
                    self.bell_shrine_data.bell_ring_count += 1
                    self.bell_shrine_scene.ring_bell()
                    self.set_toast("The sunken bell tolls... the stone dais beneath you plunges down a deep shaft!", 4.0)
                else:
                    self.set_toast("Rusted counterweight chains groan as the stone platform rises back up the shaft...", 3.8)
                self._record_story_step(story_quests.BELL_STEP)
        elif k == "overworld_npc":
            npc = ix.target
            loc_lbl = (
                "The Star Sanctum"
                if npc.npc_id == "stargazer_astrid"
                else ("Lantern Fen" if npc.npc_id in ("lamplighter_wick", "bog_witch_maren") else "Grand Merchant Faire")
            )
            if npc.npc_id == "watchman_malachi":
                loc_lbl = "Cinderstead Outskirts"
            if npc.role == "necromancer":
                loc_lbl = "Gallowmere Cemetery"
            elif npc.role == "clanfolk":
                loc_lbl = "Hearthwind Camp"
            elif npc.role == "dwarf_miner":
                loc_lbl = "Dwarven Mountains"
            delivered = self._try_deliver_quest_to_npc(npc, loc_lbl, rgb=(246, 232, 198))
            if npc.role == "necromancer":
                self._visit_exile(npc, delivered=delivered is not None)
            if npc.role == "clanfolk" and delivered is None:
                self._open_clanfolk_menu(npc)
            elif npc.role == "dwarf_miner":
                self._open_miner_menu(npc)
            elif self._open_voyage(npc):
                pass
            elif npc.npc_id == AUCTIONEER_ID:
                self._open_auctioneer_menu(npc)
            elif getattr(npc, "shop_id", ""):
                self._active_merchant = npc
                self.merchant_dialog_ui.open(npc.name, npc.title, shop_id=npc.shop_id, target=npc)
            elif delivered is None:
                if npc.npc_id == "stargazer_astrid":
                    from assets.npcs.townsfolk import pick_astrid_dialogue

                    hist_texts = [e.text for e in self.world_history.entries]
                    has_star = any(
                        (it is not None and it.item_id == "fragment_of_a_dead_star")
                        for i in range(self.profile.inventory.capacity)
                        for it in (self.profile.inventory.get_slot(i),)
                    )
                    line = pick_astrid_dialogue(npc, hist_texts, has_dead_star=has_star)
                else:
                    line = self._npc_talk_line(npc)
                npc.chat_text = line
                npc.chat_until = self.elapsed + 5.5
                self.mmo.push_dialogue(npc.name, loc_lbl, line, rgb=(246, 232, 198))
        elif k == "enter_zone":
            if ix.target == "tavern":
                self.enter_tavern()
            else:
                self.enter_interior(ix.target)
        elif k == "enter_dungeon":
            self.enter_tomb(theme=ix.target)
        elif k == "mine":
            self._handle_mine_button()
        elif k == "campfire":
            self.open_cooking()
        elif k == "cemetery_gate":
            self._toggle_cemetery_gate()
        elif k == "cinder_city_gate":
            self._toggle_cinder_city_gate()
        elif k == "cinder_gideon":
            self.cinder_life.talk_to_gideon()
        elif k == "cinder_bell":
            self.cinder_life.use_bell()
        elif k == "cinder_infirmary":
            self.cinder_life.rest_at_infirmary()
        elif k == "garden_gate":
            self._toggle_garden_gate()
        elif k == "garden":
            self._handle_garden_bed(ix.target)
        elif k == "compost_bin":
            self._handle_compost_bin()
        elif k == "pond":
            self._handle_fish_pond()
        elif k == "mailbox":
            self._handle_mailbox(ix.target)
        elif k == "daily_forage":
            self._handle_daily_forage(ix.target)
        elif k == "inn_station":
            self._handle_inn_station_prop(ix.target)
        elif k == "frontier_outpost":
            self._handle_frontier_outpost_prop(ix.target)
        elif k == "host_stronghold":
            self._handle_stronghold_prop(ix.target)
        elif k == "beachhead":
            self._handle_beachhead_prop()
        elif k == "herb":
            self._handle_herb_button()
        elif k == "fish":
            self._handle_fish_button()

    def try_pitch_camp(self) -> bool:
        """Pitch a 3D camp ~2.85u ahead, or pack up an adjacent player-placed campfire."""
        if self.player_effects.is_stopped:
            self.set_toast("Frozen in time by Archmage's Stop!", 2.0)
            return False
        if self.current_zone == "tavern":
            self.set_toast("No need to pitch a tent — there are warm beds upstairs!", 2.4)
            return False
        if self.current_zone == "library":
            self.set_toast("No need to pitch a tent inside Crownwatch Library!", 2.4)
            return False
        if self.current_zone == "auction_hall":
            self.set_toast("No need to pitch a tent inside the Auction House!", 2.4)
            return False
        if self.current_zone in SITE_BY_ZONE:
            place = "bank" if SITE_BY_ZONE[self.current_zone].service == "bank" else "shop"
            self.set_toast(f"No need to pitch a tent inside the {place}!", 2.4)
            return False
        if self.current_zone == "castle":
            self.set_toast("Can't pitch a camp inside Crownwatch Castle!", 2.4)
            return False
        if self.current_zone == "tomb":
            self.set_toast("Can't pitch a camp inside the Sunken Sun Tomb!", 2.4)
            return False
        if self.is_profession_busy:
            self.set_toast("Finish your current activity before pitching camp!", 2.2)
            return False

        # If standing right next to an existing pitched camp, dissipate/pack it up!
        nearby_camp = self.world_scene.find_nearby_player_camp(self.player.x, self.player.z, max_dist=4.4)
        if nearby_camp is not None:
            ncx, ncz = nearby_camp
            fire_xy = self.world_scene.remove_player_camp(ncx, ncz)
            if fire_xy is not None:
                self.atmo.remove_campfire_light(fire_xy[0], fire_xy[1])
            self.mmo.notify_local_player_camp_packed(ncx, ncz)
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
        self.mmo.notify_local_player_camp(cx, cz)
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

    def _submit_chat_input(self, raw_text: str) -> None:
        """Process a submitted chat line or slash-command emote (e.g. `/sit`)."""
        from assets.npcs.mmo_sim import ChatMessage
        from core.chat_commands import EMOTE_REGISTRY, parse_chat_input

        sub = parse_chat_input(raw_text)
        if sub.kind == "empty":
            return
        if sub.kind == "chat":
            zone_lbl = (
                dominant_biome(self.player.x, self.player.z).replace("_", " ").title()
                if self.current_zone == "overworld"
                else self.current_zone.replace("_", " ").title()
            )
            self.mmo.push_dialogue("You", zone_lbl, sub.text, rgb=(162, 242, 186))
            return
        if sub.kind == "worldevent":
            sim = self.profile.emergence.world_event_sim
            self.mmo.push_system(sim.debug_command(sub.text), rgb=(190, 210, 255))
            self._world_event_timer = 9.0  # stage the boss/party this frame
            return
        if sub.kind == "emote" and sub.emote_id is not None:
            if self.player_effects.is_stopped:
                self.set_toast("Frozen in time by Archmage's Stop!", 2.0)
                return
            spec = EMOTE_REGISTRY.get(sub.emote_id)
            if self.player.active_emote == sub.emote_id:
                self.player.clear_emote()
                msg = spec.end_text if spec else "You stop emoting."
            else:
                if not self.player.grounded or self.player.in_water:
                    act_word = "sit" if sub.emote_id == "sit" else f"/{sub.command or sub.emote_id}"
                    self.mmo.push_chat(
                        ChatMessage(
                            sender="",
                            biome="Emote",
                            text=f"You can only {act_word} while standing on solid ground.",
                            rgb=(255, 168, 118),
                            is_system=True,
                            channel="general",
                        )
                    )
                    return
                self.fishing.cancel()
                self.mining.cancel()
                if sub.emote_id == "sit":
                    self.player.cancel_wave_unsheath()
                    if self.combat.is_weapon_visibly_drawn:
                        self.combat.sheath_weapon()
                    self._sync_player_weapon_grip()
                    self.player.set_emote(sub.emote_id)
                elif (
                    sub.emote_id == "wave"
                    and self.combat.is_weapon_visibly_drawn
                    and bool(getattr(self.combat.weapon, "two_handed", False))
                    and not bool(getattr(self.combat.weapon, "dual_wield", False))
                ):
                    self.combat.sheath_weapon()
                    self._sync_player_weapon_grip()
                    self.player.set_emote(
                        sub.emote_id,
                        two_handed_wave=True,
                        on_wave_unsheath=self.combat.unsheath_weapon,
                    )
                elif sub.emote_id == "bow" and (
                    self.combat.is_weapon_visibly_drawn
                    or (self.player.has_offhand and not self.combat.has_weapon_equipped)
                ):
                    # Sheath weapon(s)/shield first, bow, then restore the original hand state.
                    self.player.cancel_wave_unsheath()
                    self.combat.sheath_weapon()
                    self._sync_player_weapon_grip()
                    self.player.set_emote(
                        sub.emote_id,
                        bow_sheath=True,
                        on_wave_unsheath=self._restore_weapon_after_bow,
                    )
                else:
                    if self.player.wave_two_handed_sequence or self.player.bow_sheath_sequence:
                        self.player.clear_emote(restore_weapon=True)
                    self._sync_player_weapon_grip()
                    self.player.set_emote(sub.emote_id)
                msg = spec.start_text if spec else sub.text
                self.mmo.push_chat(
                    ChatMessage(
                        sender="",
                        biome="Emote",
                        text=msg,
                        rgb=(248, 214, 134),
                        is_system=True,
                        channel="general",
                    )
                )
                if (
                    spec is not None
                    and spec.reciprocate_chance > 0.0
                    and self.current_zone == "overworld"
                ):
                    self.mmo.notify_local_player_emote(
                        sub.emote_id,
                        self.player.x,
                        self.player.z,
                        reciprocate_chance=spec.reciprocate_chance,
                    )
                return
            self.mmo.push_chat(
                ChatMessage(
                    sender="",
                    biome="Emote",
                    text=msg,
                    rgb=(248, 214, 134),
                    is_system=True,
                    channel="general",
                )
            )
            return
        if sub.kind == "error" and sub.text:
            self.mmo.push_chat(
                ChatMessage(
                    sender="",
                    biome="System",
                    text=sub.text,
                    rgb=(255, 132, 118),
                    is_system=True,
                    channel="general",
                )
            )

    def handle_input(self, key: str) -> None:
        if key == "f8":
            self.trigger_quick_restart()
            return
        self.tab_focus.sync()
        if key in ("left mouse down", "left mouse up", "right mouse down", "double click", "scroll up", "scroll down"):
            self.tab_focus.note_interaction()
        if self.show_exit_confirm:
            if key in ("y", "enter", "return"):
                self._confirm_exit_game()
            elif key in ("n", "escape"):
                self._cancel_exit_confirm()
            return
        if self._input_tavern_games(key):
            return

        if self.combat.is_ko:
            if self._pending_spell_target is not None:
                self._cancel_spell_targeting()
            if key in ("space", "enter", "return", "r"):
                self._acknowledge_ko_respawn()
            elif key == "p":
                out_p = self.save_screenshot()
                self.set_toast(f"Saved screenshot: {out_p.name}")
            return

        if self._input_modals(key):
            return

        if self._input_targeting(key):
            return

        if self._input_windows(key):
            return

        if self._input_screens(key):
            return

        if self._input_right_click(key):
            return
        if self.show_help:
            return

        if (
            key in ("enter", "return")
            and not self.catch_book.is_open
            and not self.full_map.is_open
            and not self.tavern_dice.is_active
            and not self._is_tavern_cards_active()
            and not self.tavern_darts.is_active
            and not self.tavern_bar.is_active
        ):
            self.mmo_vis.open_chat_input()
            return

        self._input_world(key)

    def _input_tavern_games(self, key) -> bool:
        """Darts, the bar stool and Poker Dice each take all input while active. True when consumed."""
        if self._input_tavern_darts(key):
            return

        if self._input_tavern_bar(key):
            return

        if self._input_tavern_dice(key):
            return
        if self._is_tavern_cards_active() and self.tavern_cards_vis is not None:
            if self.tavern_cards_vis.handle_input(key):
                return True
            if key == "p":
                out_p = self.save_screenshot()
                self.set_toast(f"Saved screenshot: {out_p.name}")
                return True
            return True
        return False

    def _input_tavern_darts(self, key) -> bool:
        """Keys while throwing darts. True when consumed."""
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
            return True
        return False

    def _input_tavern_bar(self, key) -> bool:
        """Keys while seated at the bar. True when consumed."""
        if self.tavern_bar.is_active:
            if key == "escape":
                self.stop_tavern_bar()
            elif key in ("e", "1"):
                ok, msg = self.tavern_bar.order_cider(self.profile.currency)
                if ok:
                    self.persist()
                    self.inventory_ui.refresh_currency()
                if msg:
                    inn = self.tavern_data.serve_bar_seat(self.tavern_bar.seat_z, self.elapsed, line=msg)
                    if inn is not None:
                        self.mmo.push_dialogue(inn.name, "Tavern", msg, rgb=(255, 228, 152))
            elif key in ("f", "space", "left mouse down"):
                if key == "left mouse down" and (
                    self.inventory_ui.is_pointer_over()
                    or self.mmo_vis.is_pointer_over_chat()
                    or self.inn_lodging_ui.is_open
                ):
                    return True
                self.tavern_bar.take_sip()
            elif key == "r":
                self.inn_lodging_ui.open(self.tavern_data, self.profile.currency)
            elif key == "p":
                out_p = self.save_screenshot()
                self.set_toast(f"Saved screenshot: {out_p.name}")
            return True
        return False

    def _input_tavern_dice(self, key) -> bool:
        """Keys while playing Poker Dice. True when consumed."""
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
            return True
        return False

    def _input_modals(self, key) -> bool:
        """Chat entry, confirm dialogs and reading overlays. True when consumed."""
        if self.mmo_vis.is_chat_input_active:
            _consumed, submitted = self.mmo_vis.handle_chat_key(key)
            if submitted is not None:
                self._submit_chat_input(submitted)
            return True

        if self.discard_modal.is_open:
            self.discard_modal.handle_input(key)
            return True

        if self.story_note_ui.is_open:
            self.story_note_ui.handle_input(key)
            return True

        if self.compose_mail_ui.is_open:
            self.compose_mail_ui.handle_input(key)
            return True
        if self.letter_ui.is_open:
            self.letter_ui.handle_input(key)
            return True
        if self.almanac_ui.is_open:
            self.almanac_ui.handle_input(key)
            return True

        if self.disenchant_modal.is_open:
            self.disenchant_modal.handle_input(key)
            return True

        if self.side_job_modal.is_open:
            self.side_job_modal.handle_input(key)
            return True

        if self.split_modal.is_open:
            self.split_modal.handle_input(key)
            return True

        if (
            key in ("left mouse down", "double click")
            and self.mercenary_inv_ui.selected_slot is not None
            and self.pending_split is None
            and not self.mercenary_inv_ui.is_pointer_over()
        ):
            # A merc item is picked up on the cursor: clicking the world drops (discards) it.
            self.mercenary_inv_ui.drop_selected_outside()
            return True
        return False

    def _input_targeting(self, key) -> bool:
        """Spell aiming, a held stack split, and Tab focus. True when consumed."""
        if self._pending_spell_target is not None:
            if key == "right mouse down" and self.spell_bar_ui.is_pointer_over() and self._aim_action_slot():
                self._rmb_on_bar = True
                return True
            if key in ("escape", "right mouse down"):
                self._cancel_spell_targeting(toast=f"Cancelled {self._pending_spell_target.spell_name}.")
                return True
            if key in ("left mouse down", "double click"):
                self._resolve_spell_target_click()
                self._split_click_suppress_until = time.monotonic() + 0.08
                return True

        if self.pending_split is not None:
            if key in ("escape", "right mouse down"):
                self._cancel_pending_split()
                return True
            if key in ("left mouse down", "double click"):
                if time.monotonic() < self._split_click_suppress_until:
                    return True
                if self.inventory_ui.is_open and self.inventory_ui.panel_locked:
                    pslot = self.inventory_ui._slot_at_cursor()
                    if pslot is not None:
                        self._place_split_in_player_slot(pslot)
                        return True
                if self.mercenary_inv_ui.visible and self.mercenary_inv_ui.panel_locked:
                    mslot = self.mercenary_inv_ui.slot_at_cursor()
                    if mslot is not None:
                        self._place_split_in_merc_slot(mslot)
                        return True
                if self.merchant_shop_ui.is_open and self.merchant_shop_ui.is_pointer_over():
                    self._sell_pending_split()
                    return True
                if not self.inventory_ui.is_pointer_over() and not self.mercenary_inv_ui.is_pointer_over():
                    self._cancel_pending_split()
                    self._split_click_suppress_until = time.monotonic() + 0.08
                return True

        if key in ("left mouse down", "left mouse up", "double click") and time.monotonic() < self._split_click_suppress_until:
            return True

        if key == "tab":
            # Confirm dialogs returned above; the help overlay covers any window behind it.
            if not self.show_help:
                self.tab_focus.cycle()
            return True
        return False

    def _input_windows(self, key) -> bool:
        """Route a key to whichever window or context menu is open. True when consumed."""
        if self.explorer_menu_ui.is_open:
            if key == "escape":
                self.explorer_menu_ui.close()
                return True
            if len(key) == 1 and key.isdigit() and self.explorer_menu_ui.handle_input(key):
                return True
            if key == "left mouse down":
                if self.explorer_menu_ui.handle_click():
                    return True

        if self.explorer_trade_ui.is_open:
            if key == "escape":
                self.explorer_trade_ui.close()
                return True
            if key == "left mouse down" and self.explorer_trade_ui.is_pointer_over():
                if self.explorer_trade_ui.handle_click():
                    return True

        if self.card_game_ui.is_open:
            self.card_game_ui.handle_input(key)
            return True
        if self.auction_ui.is_open:
            self.auction_ui.handle_input(key)
            return True
        if self.war_table_ui.is_open:
            self.war_table_ui.handle_input(key)
            return True
        if self.fort_command_ui.is_open:
            self.fort_command_ui.handle_input(key)
            return True
        if self.castle_court_ui.is_open:
            self.castle_court_ui.handle_input(key)
            return True
        if self.holdings_ui.is_open:
            self.holdings_ui.handle_input(key)
            return True
        if self.history_book_ui.is_open:
            self.history_book_ui.handle_input(key)
            return True
        if self.spellbook_ui.is_open:
            if not (key == "left mouse down" and self.spell_bar_ui.press()):
                self.spellbook_ui.handle_input(key)
            return True
        if self.cleric_dialog_ui.is_open:
            if self.cleric_dialog_ui.handle_input(key):
                return True
        if self.merchant_dialog_ui.is_open:
            if self.merchant_dialog_ui.handle_input(key):
                return True
        if self.npc_menu_ui.is_open:
            if self.npc_menu_ui.handle_input(key):
                return True
        if self.merchant_shop_ui.is_open and self.merchant_shop_ui.confirm_slot is not None:
            self.merchant_shop_ui.handle_input(key)
            return True
        if self.cooking_ui.is_open:
            if key in ("escape", "f"):
                self.cooking_ui.close()
                return True
            if key == "left mouse down" and self.cooking_ui.handle_click():
                return True
        if self.inventory_ui.is_open and not self.full_map.is_open and key in ("left mouse down", "left mouse up", "double click", "scroll up", "scroll down"):
            if self.inventory_ui.handle_input(key):
                return True
        if self.merchant_shop_ui.is_open:
            self.merchant_shop_ui.handle_input(key)
            return True
        if self.mercenary_hire_ui.visible:
            if key == "escape":
                self.mercenary_hire_ui.hide()
            else:
                self.mercenary_hire_ui.handle_key(key)
            return True
        if self.fortress_notes_ui.is_open:
            if key in ("escape", "f"):
                self.fortress_notes_ui.close()
            return True
        if self.forestman_toll_ui.is_open:
            self.forestman_toll_ui.handle_input(key)
            return True
        if self.fence_fee_ui.is_open:
            self.fence_fee_ui.handle_input(key)
            return True

        if self._input_inn_lodging(key):
            return

        if self.stash_ui.is_open:
            if key in ("escape", "i"):
                self.stash_ui.close()
            return True

        if self.notice_board_ui.is_open:
            if key in ("escape", "f"):
                self.notice_board_ui.close()
            elif key in ("1", "2", "3", "4", "5"):
                self._handle_notice_board_slot(int(key) - 1)
            return True
        return False

    def _input_inn_lodging(self, key) -> bool:
        """Rent, buy and pantry keys on the innkeeper's lodging panel. True when consumed."""
        if self.inn_lodging_ui.is_open:
            if key == "escape":
                self.inn_lodging_ui.close()
            elif key == "1":
                ok, rm_num, msg = self.tavern_data.rent_room_for_night(self.profile.currency)
                if ok:
                    self.profile.rented_tavern_room = self.tavern_data.rented_room_number
                    self.profile.rented_tavern_hours_remaining = self.tavern_data.rented_room_hours_remaining
                    if rm_num is not None:
                        self.world_history.record(f"You rented Room {rm_num} for 24 hours at The Pinecrest Inn.", category="inn")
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
                    self.profile.rented_tavern_room = None
                    self.profile.rented_tavern_hours_remaining = 0.0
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
                # Supply Bramwell's Inn Pantry by consuming an actual fresh fish or herb from your inventory!
                em = self.profile.emergence
                ok, _kind, specimen, pay, new_sp = em.pantry.deliver_from_inventory(
                    self.profile.inventory, self.profile.currency
                )
                if not ok:
                    msg = "Bring a fresh fish or wild herb in your pack to supply Bramwell's pantry!"
                else:
                    em.record_event(f"You supplied fresh {specimen} to The Pinecrest Inn for {new_sp}")
                    self.persist()
                    self.inventory_ui.refresh()
                    self.inventory_ui.refresh_currency()
                    self.inn_lodging_ui.refresh(self.tavern_data, self.profile.currency)
                    msg = f"Sold fresh {specimen} for +{pay}c! Tonight's Special: {new_sp}"
                inn = next((n for n in self.tavern_data.npcs if n.role == "innkeeper"), None)
                if inn is not None:
                    inn.chat_text = msg
                    inn.chat_until = self.elapsed + 5.5
                    self.mmo.push_dialogue(inn.name, "Tavern", msg, rgb=(166, 244, 184))
            return True
        return False

    def _input_screens(self, key) -> bool:
        """Escape, Catch Book, map, help and window toggles. True when consumed."""
        if key == "escape":
            if self.catch_book.is_open:
                self.toggle_catch_book()
                return True
            if self.full_map.is_open:
                self.toggle_full_map()
                return True
            if self.mercenary_inv_ui.visible:
                self.toggle_mercenary_inventory()
                return True
            if self.inventory_ui.is_open:
                self.inventory_ui.close()
                return True
            if self.show_help:
                self.show_help = False
                self.help_root.enabled = False
                return True
            if self.mmo_vis.is_chat_expanded:
                self.mmo_vis.set_chat_mode("compact")
                self.set_toast("Chat: Compact", 1.4)
                return True
            self.open_exit_confirm()
            return True

        if key == "c":
            self.toggle_catch_book()
            return True

        if self.catch_book.is_open:
            if key in ("up arrow", "w"):
                self.catch_book.move_selection(-1)
            elif key in ("down arrow", "s"):
                self.catch_book.move_selection(1)
            elif key == "scroll up":
                self.catch_book.scroll(-1)
            elif key == "scroll down":
                self.catch_book.scroll(1)
            elif key == "a":
                self.catch_book.step_selection(-1)
            elif key == "d":
                self.catch_book.step_selection(1)
            elif key == "1":
                self.catch_book.set_tab("fishing")
            elif key == "2":
                self.catch_book.set_tab("mining")
            elif key == "3":
                self.catch_book.set_tab("herbalism")
            elif key == "4":
                self.catch_book.set_tab("cooking")
            elif key == "5":
                self.catch_book.set_tab("alchemy")
            elif key == "6":
                self.catch_book.set_tab("forging")
            elif key == "7":
                self.catch_book.set_tab("pets")
            elif key == "v":
                self.catch_book.toggle_shiny_display()
            elif key == "p":
                p = self.save_screenshot()
                self.set_toast(f"Saved screenshot: {p.name}")
            return True

        if key == "m":
            self.cycle_map_mode()
            return True

        if self.full_map.is_open:
            if key == "left mouse down":
                self.full_map.handle_click()
            elif key == "p":
                out_p = self.save_screenshot()
                self.set_toast(f"Saved screenshot: {out_p.name}")
            return True

        if key in ("?", "/"):
            self.show_help = not self.show_help
            if self.show_help:
                self._ensure_help_ui()
            self.help_root.enabled = self.show_help
            return True

        if key == "f1":
            self.show_hud = not self.show_hud
            self.hud_root.enabled = self.show_hud
            return True

        if key == "i":
            self.toggle_inventory()
            return True

        if key == "o":
            self.toggle_mercenary_inventory()
            return True

        if key == "l":
            self.toggle_spellbook()
            return True

        if key == "y":
            if self.card_game_ui.is_open and self.card_game_ui.mode == "binder":
                self.card_game_ui.close()
            else:
                self.card_game_ui.open_binder()
            return True
        if key == "h":
            self._toggle_almanac()
            return True
        return False

    def _input_right_click(self, key) -> bool:
        """Right click on the action bar, windows and buffs. True when consumed."""
        if key == "right mouse down":
            if self.spell_bar_ui.is_pointer_over() and self._aim_action_slot():
                self._rmb_on_bar = True
                return True
            if self.explorer_trade_ui.is_open and self.explorer_trade_ui.handle_right_click():
                return True
            if self.cooking_ui.is_open and self.cooking_ui.handle_right_click():
                return True
            if self.mercenary_inv_ui.visible and self.mercenary_inv_ui.handle_right_click():
                return True
            handled_buff, cancelled_buff = self.buff_bar_ui.handle_right_click(self.player_effects)
            if handled_buff:
                if cancelled_buff is not None:
                    self._sync_character_stats()
                    self.player_aura_vis.update(
                        self.player_effects,
                        self.player.x,
                        self.player.y,
                        self.player.z,
                        self.elapsed,
                        visible=(not self.catch_book.is_open and not self.full_map.is_open),
                    )
                    self.set_toast(f"Removed {cancelled_buff.name}.", 2.0)
                return True
            if self.inventory_ui.is_open:
                self.inventory_ui.handle_right_click()
                return True
        return False

    def _input_world(self, key):
        """Gameplay keys: contextual action, attacks, action slots, stances, camera, time and toggles."""
        if key == "f":
            self._handle_contextual_action()
        elif key == "e" and self.current_zone == "tavern":
            near_npc = self.tavern_data.find_nearby_npc(self.player.x, self.player.y, self.player.z)
            if near_npc is not None and near_npc.role == "innkeeper":
                self.start_tavern_bar()
        elif key == "r" and self.current_zone == "tavern":
            near_npc = self.tavern_data.find_nearby_npc(self.player.x, self.player.y, self.player.z)
            if near_npc is not None and near_npc.role == "innkeeper":
                self.inn_lodging_ui.open(self.tavern_data, self.profile.currency)
            elif near_npc is not None and near_npc.floor == 1:
                self.start_tavern_dice(opponent=near_npc)
            elif self.tavern_data.is_near_dice_table(self.player.x, self.player.y, self.player.z):
                self.start_tavern_dice()
        elif key == "left mouse down" and self.spell_bar_ui.press():
            return
        elif key in ("j", "left mouse down"):
            if key == "left mouse down" and self._is_staff_charge_targeting_active():
                if (
                    self.inventory_ui.is_pointer_over()
                    or self.mercenary_inv_ui.is_pointer_over()
                    or self.mmo_vis.is_pointer_over_chat()
                    or self.overworld_minimap.is_pointer_over()
                    or self.tomb_minimap.is_pointer_over()
                    or self.indoor_clock.is_pointer_over()
                    or self.buff_bar_ui.is_pointer_over()
                    or self.spell_bar_ui.is_pointer_over()
                    or close_click_recent()
                ):
                    return
                self._handle_staff_charge_cast()
                return
            if key == "left mouse down" and (
                self.inventory_ui.is_pointer_over()
                or self.mercenary_inv_ui.is_pointer_over()
                or self.mmo_vis.is_pointer_over_chat()
                or self.overworld_minimap.is_pointer_over()
                or self.tomb_minimap.is_pointer_over()
                or self.indoor_clock.is_pointer_over()
                or self.health_bar_ui.is_pointer_over()
                or self.merc_health_bar_ui.is_pointer_over()
                or self.summon_buff_bars_ui.is_pointer_over()
                or self.buff_bar_ui.is_pointer_over()
                or self.spell_bar_ui.is_pointer_over()
                or close_click_recent()
            ):
                return
            self._handle_attack_button()
        elif key == "b":
            self.try_pitch_camp()
        elif key in SLOT_KEYS:
            self._use_action_slot(SLOT_KEYS.index(key))
        elif key in ("z", "space") and self.player_effects.is_stopped:
            self.set_toast("Frozen in time by Archmage's Stop!", 2.0)
        elif key == "z":
            if not self.combat.has_weapon_equipped:
                self.set_toast("No weapon equipped.", 1.6)
            else:
                if self.player.wave_two_handed_sequence or self.player.bow_sheath_sequence:
                    self.player.clear_emote(restore_weapon=False)
                drawn = self.combat.toggle_sheath()
                self._sync_player_weapon_grip()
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
            self.cam_rig.reframe(self.player)
            self.set_toast("Camera re-framed", 1.2)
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
        elif key == "scroll up" and self.mmo_vis.is_pointer_over_chat():
            self.mmo_vis.scroll_chat(3 if self.mmo_vis.is_chat_expanded else 1)
        elif key == "scroll down" and self.mmo_vis.is_pointer_over_chat():
            self.mmo_vis.scroll_chat(-(3 if self.mmo_vis.is_chat_expanded else 1))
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
        elif key == "f2":
            self.profile.sun_shadows = not self.profile.sun_shadows
            self.atmo.set_shadows(self.profile.sun_shadows)
            self.persist()
            self.set_toast(f"Sun Shadows: {'ON' if self.profile.sun_shadows else 'OFF'}", 2.0)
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
        self.persist(flush=True)
        if self.updater.start():
            self.set_toast("Checking for updates on origin/main...", 4.0)

    def _compute_contextual_hint(self) -> tuple[str, tuple[int, int, int], tuple[int, int, int]] | None:
        """Return (label, text_rgb, bg_rgb) for the closest interactable object, or None."""
        if self.is_profession_busy or self.show_help or self.modals.blocks_hint():
            return None
        near_drop = self.combat.find_nearest_ground_item(self.player.x, self.player.z)
        if near_drop is not None:
            from assets.items import parse_item_rarity

            rar = parse_item_rarity(getattr(near_drop.item, "rarity", "common"))
            return f"[F] Pick Up {near_drop.item.name}", rar.color_rgb, (22, 24, 36)
        ix = self._resolve_interaction(include_professions=False)
        if ix is None or not ix.show_hint:
            if self.current_zone == "overworld" and not self.explorer_menu_ui.is_open and not self.explorer_trade_ui.is_open:
                near_exp = find_nearby_explorer(self.player.x, self.player.z, self.mmo.players, radius=EXPLORER_INTERACT_RADIUS)
                if near_exp is not None:
                    return f"[F] Interact with {near_exp.profile.handle}", (248, 226, 156), (22, 26, 38)
            return None
        return ix.label, ix.text_rgb, ix.bg_rgb

    def _compute_profession_thought(self) -> str | None:
        """Return 'mining', 'herbalism', or 'fishing' when near a profession node (unified via `_resolve_interaction`)."""
        if (
            self.is_profession_busy
            or self.show_help
            or self.modals.blocks_hint()
            or self.show_exit_confirm
            or self.is_indoor_safe_zone
        ):
            return None
        if self.combat.find_nearest_ground_item(self.player.x, self.player.z) is not None:
            return None
        ix = self._resolve_interaction(include_professions=True)
        if ix is None:
            return None
        if ix.kind == "mine":
            deps = self.active_deposits
            return "mining" if find_nearby_deposit(self.player.x, self.player.z, deps, include_depleted=False) is not None else None
        if ix.kind == "herb":
            return "herbalism"
        if ix.kind == "fish":
            return "fishing"
        return None

    def _apply_zone_static_lighting(self) -> None:
        """Apply fog-free static sun & ambient lighting from the active `ZoneSpec`."""
        scene.fog_density = 0.0
        zspec = self.zones.get(self.current_zone)
        if zspec is not None:
            self.atmo.sun_light.color = color.rgb32(*zspec.sun_rgb)
            self.atmo.ambient_light.color = color.rgb32(*zspec.ambient_rgb)

    @staticmethod
    def _window_has_focus() -> bool:
        """True when the game window is foreground (defaults True if unknown)."""
        try:
            return bool(application.base.win.getProperties().getForeground())
        except Exception:
            return True

    def _release_held_keys_on_focus_loss(self) -> None:
        """Alt-tabbing away swallows key-up events, leaving keys 'held' forever
        (the character keeps running). Zero every held key while unfocused."""
        if self._window_has_focus():
            return
        for k in list(held_keys.keys()):
            if held_keys[k]:
                held_keys[k] = 0

    def update(self) -> None:
        """Per-frame entry point: services, world clock, gameplay, effects, the current zone and the HUD."""
        self._release_held_keys_on_focus_loss()
        dt = max(1e-4, min(0.05, utime.dt))
        self.elapsed += dt
        self.fps_ema = self.fps_ema * 0.90 + (1.0 / dt) * 0.10
        self._flush_pending_save()
        self.spellbook_ui.update()  # hover description
        self.war_table_ui.update(dt)  # raider turns & move playback
        self.card_game_ui.update(dt)  # AI turn beat & real-life holographic shimmer
        self.history_book_ui.tick(dt)  # 20 s live refresh of the Chronicle (inventory- or library-opened)
        self.auction_ui.tick(dt)
        self._update_auction_events(dt)
        self._update_holdings_events(dt)
        self._update_portal_teleport(dt)
        self._update_world_event(dt)
        self._drain_blood_moon_notices()

        # Poll manually-triggered updater (never runs automatically)
        upd_res = self.updater.poll_result()
        if upd_res is not None:
            self.set_toast(upd_res.message, 4.5)
            if upd_res.should_restart:
                self.persist(flush=True)
                self._pending_restart_timer = 2.0

        if self._pending_restart_timer is not None:
            self._pending_restart_timer -= dt
            if self._pending_restart_timer <= 0.0:
                self._pending_restart_timer = None
                self.persist(flush=True)
                spawn_restarted_game(self.repo_dir)
                application.quit()
                return

        # Always regenerate ore deposits & wild herbs smoothly across overworld and visited tomb rooms
        tick_deposits(self.world_data.ore_deposits, dt)
        if self.tomb_dungeon is not None:
            tick_deposits(self.tomb_dungeon.all_deposits, dt)
        tick_deposits(self.cinder_city_data.ore_deposits, dt)
        tick_herbs(self.world_data.herb_nodes, dt)
        self.world_scene.sync_garden(self.profile.garden, self.world_history.calendar.total_hours)
        self.world_scene.sync_pond(self.profile.pond, self.world_history.calendar.total_hours)
        self.world_scene.sync_mailboxes(self.profile.emergence.mailbox.unread_count > 0)
        from world.flats_data import TIDE

        _cal_day = int(self.world_history.calendar.year) * 100 + int(self.world_history.calendar.day)
        self.world_scene.sync_daily_forage(
            self.profile.emergence.daily_forage.uncollected_spots(
                _cal_day,
                rain_soak=getattr(self.profile.emergence.weather_fronts, "rain_soak", None),
                tide_level=float(TIDE.level),
            )
        )
        self._sync_inn_stations()
        self._sync_frontier_outposts()
        self._sync_explorer_careers()

        if self.catch_book.is_open:
            from ursina import scene

            scene.fog_density = 0.0
            self.atmo.apply_studio_lighting()
            self.catch_book.update(dt, self.elapsed)
            return

        self._tick_world_clock(dt)

        if self.combat.is_ko:
            self._update_ko_sequence(dt)
            # The full combat-visual update is skipped while KO'd; keep the held weapon falling to the ground.
            self.combat_vis.update_ko_weapon(
                self.combat, self.player, self.player.x, self.player.y, self.player.z, self.player.facing_deg
            )

        self._sync_staff_charge_cursor()

        self._tick_gameplay(dt)

        charge_dt = dt * getattr(self, "player_stats", CharacterStats()).charge_regen_multiplier
        refreshed_staves = self.profile.inventory.tick_staff_charges(charge_dt)
        if refreshed_staves and self.inventory_ui.is_open:
            self.inventory_ui.refresh()
        if self.profile.spellbook.tick(charge_dt) and self.spellbook_ui.is_open:
            self.spellbook_ui.refresh()
        self.profile.emergence.tick_npc_needs(dt, self.time_of_day)
        self.atmo.blood_moon = self.profile.emergence.blood_moon.intensity
        sky = self.atmo.update(
            self.time_of_day,
            self.elapsed,
            Vec3(self.player.x, self.player.y, self.player.z),
            dt=dt,
            fog_offset=self.cam_rig.extra_distance,
        )
        self._tick_zone(dt, sky)

        self._tick_player_effects(dt)

        self._tick_hud(dt, sky)

    def _apply_player_control(self) -> None:
        """Act on a grab or shove the last combat tick landed on the player."""
        control, self.combat.player_control = self.combat.player_control, None
        if control is None or self.combat.hp <= 0:
            return
        if control[0] == "hold":
            if self.player_effects.hold(control[1]):
                self.player.vx = self.player.vz = 0.0
                self.set_toast("Caught in a claw! You can still fight.", 1.6)
        else:
            self.player.shove(control[1], control[2])

    def _fade_water_walking(self) -> None:
        """Let the feet sink over the spell's last seconds, and say so once, while there is still time to act."""
        left = self.player_effects.water_walk_left_s
        fading = 0.0 < left <= WATER_WALK_WARN_S
        self.player.water_sink = 0.24 * (1.0 - left / WATER_WALK_WARN_S) if fading else 0.0
        if fading and not self._water_walk_warned and self.player.in_water:
            self.set_toast("Your footing ripples. Water Walking is about to fail!", 3.0)
            self._water_walk_warned = True
        elif not fading:
            self._water_walk_warned = False

    def _update_tide_notice(self) -> None:
        """Tell a player in the Drowning Flats what the tide is doing, once for each turn of it."""
        if self.current_zone != "overworld" or not farshore.is_far(self.player.x):
            self._last_tide_notice = ""
            return
        if not farshore.in_flats(self.player.x, self.player.z):
            return
        notice = farshore.flats.tide_notice(self.time_of_day)
        if notice != self._last_tide_notice:
            self._last_tide_notice = notice
            self.set_toast(notice, 4.0)

    def _tick_world_clock(self, dt):
        """Weekly rollover and the in-game clock with everything that ages along it."""
        # Advance day/night clock and decay unattended player-pitched camps (expire after 6 in-game hours away)
        # The travelling jester moves on at each realm-week boundary (one int compare per frame).
        _wk = _week_of(self.world_history.calendar.year, self.world_history.calendar.day)
        if _wk != self._jester_week:
            first = self._jester_week < 0
            self._jester_week = _wk
            if self.world_data.set_jester_week(_wk) and not first:
                self.world_history.record(
                    f"Quill Marrowmere, the wandering jester, has set up his pitch in {self.world_data.jester_stop_label}.",
                    category="world",
                )
        farshore.flats.set_hour(self.time_of_day)
        rate = TIME_SPEEDS[self.time_speed_idx][0]
        if rate > 0.0:
            dt_game_hours = dt * rate
            self.time_of_day = (self.time_of_day + dt_game_hours) % 24.0
            self.world_history.advance_hours(dt_game_hours)
            self.profile.merc_wage_hours_left = merc_wages.tick(self.profile.merc_wage_hours_left, dt_game_hours)
            self.profile.emergence.tick_game_hours(
                dt_game_hours, inn_stash=self.profile.inn_stash, garden=self.profile.garden, pond=self.profile.pond
            )
            for t_notice in self.profile.emergence.card_tournament.drain_player_notices():
                self.mmo.push_system(t_notice, rgb=(244, 214, 128))
                self.set_toast(t_notice, 4.8)
            new_packs = self.profile.emergence.blood_moon.update(self.time_of_day, dt_game_hours)
            if new_packs:
                self._blood_requests = (self._blood_requests + new_packs)[-3:]
            self.tavern_data.sync_visiting_explorer()
            self.world_scene.sync_card_tournament_banner(
                self.profile.emergence.card_tournament.phase in ("registering", "active", "cooldown")
            )
            if self.tavern_data.no_vacancy_hours_remaining > 0.0 or self.tavern_data.rented_room_hours_remaining > 0.0:
                was_rented = self.tavern_data.rented_room_number
                cleared = self.tavern_data.tick_in_game_hours(dt_game_hours)
                self.profile.no_vacancy_hours_remaining = self.tavern_data.no_vacancy_hours_remaining
                self.profile.rented_tavern_room = self.tavern_data.rented_room_number
                self.profile.rented_tavern_hours_remaining = self.tavern_data.rented_room_hours_remaining
                if was_rented is not None and self.tavern_data.rented_room_number is None:
                    self.persist()
                    if self.inn_lodging_ui.is_open:
                        self.inn_lodging_ui.refresh(self.tavern_data, self.profile.currency)
                    self.set_toast(f"Your 24-hour rental of Room {was_rented} at The Pinecrest Inn has expired.", 3.5)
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

    def _tick_gameplay(self, dt):
        """Movement, professions and combat, frozen while a blocking screen is up."""
        if (
            not self.show_help
            and not self.show_exit_confirm
            and not self.combat.is_ko
            and not self.modals.blocks_movement()
        ):
            typing_chat = self.mmo_vis.is_chat_input_active or self.compose_mail_ui.is_open
            player_stopped = self.player_effects.is_stopped
            if player_stopped:
                if self.fishing.is_active:
                    self.fishing.cancel()
                if self.mining.is_active:
                    self.mining.cancel()
            self._apply_player_control()
            rooted = player_stopped or self.combat.is_channeling or self.player_effects.is_held
            move_f = 0.0 if (typing_chat or rooted) else ((1.0 if held_keys["w"] else 0.0) - (1.0 if held_keys["s"] else 0.0))
            move_r = 0.0 if (typing_chat or rooted) else ((1.0 if held_keys["d"] else 0.0) - (1.0 if held_keys["a"] else 0.0))
            sprint = (not typing_chat and not rooted) and bool(held_keys["shift"] or held_keys["left shift"] or held_keys["right shift"])

            if self.fishing.state in (FishingSession.WAITING, FishingSession.BITE) and (abs(move_f) > 0.1 or abs(move_r) > 0.1):
                self.fishing.cancel()
            if self.mining.state in (MiningSession.CHIPPING, MiningSession.STRIKE) and (abs(move_f) > 0.1 or abs(move_r) > 0.1):
                self.mining.cancel()

            fish_msg = self.fishing.update(dt)
            if fish_msg and self.fishing.state != FishingSession.BITE:
                self.mmo.push_system(fish_msg, rgb=(176, 212, 236))
            mine_msg = self.mining.update(dt)
            if mine_msg and self.mining.state != MiningSession.STRIKE:
                self.mmo.push_system(mine_msg, rgb=(228, 192, 146))

            busy = self.is_profession_busy
            self._sync_player_weapon_grip()
            self._update_player_guard(dt, typing_chat=typing_chat, player_stopped=player_stopped)
            self.player.water_walking = self.player_effects.is_water_walking
            self._fade_water_walking()
            self.player.update_physics(
                dt=dt,
                move_fwd=0.0 if (busy or player_stopped) else move_f,
                move_right=0.0 if (busy or player_stopped) else move_r,
                cam_yaw_deg=self.cam_rig.yaw_deg,
                sprint=sprint,
                jump=False,
                speed_multiplier=self.player_effects.total_speed_multiplier() * getattr(self, "player_stats", CharacterStats()).move_speed_multiplier,
                frozen=player_stopped,
            )
            self.cam_rig.update(dt, self.player, self.active_world, allow_input=(not typing_chat))
            self._update_pet(dt)
            self.fishing_vis.update(self.fishing, self.player.x, self.player.y, self.player.z, self.elapsed)
            self.mining_vis.update(self.mining, self.player.x, self.player.y, self.player.z, self.elapsed)

            self._update_zone_remark()
            self._update_tide_notice()
            self._update_story_props()
            self._update_merc_errand(dt)
            self._update_merc_wages()
            cur_biome_upd = dominant_biome(self.player.x, self.player.z) if self.current_zone == "overworld" else (self.active_dungeon_theme if self.current_zone == "tomb" else self.current_zone)
            if self.current_zone == "overworld" and cur_biome_upd != self._last_merc_biome:
                self._last_merc_biome = cur_biome_upd
                from assets.monsters.mercenary import merc_dialogue_key_for_biome

                if (
                    self.active_mercenary is not None
                    and self.active_mercenary.species_id == "merc_rogue"
                    and cur_biome_upd == "crownwatch"
                    and random.random() < 0.45
                ):
                    self._schedule_zone_remark("town_lay_low", chance=0.45)
                else:
                    self._schedule_zone_remark(merc_dialogue_key_for_biome(cur_biome_upd), chance=0.38)
            resting_near_campfire = (
                self.current_zone == "overworld"
                and math.hypot(self.player.vx, self.player.vz) <= 0.35
                and self.world_data.is_near_campfire(self.player.x, self.player.z, radius=4.0)
            )
            if resting_near_campfire and self.combat.hp < self.combat.max_hp and not self._was_campfire_resting:
                self.set_toast("Resting by the campfire — regenerating health faster.", 2.6)
            self._was_campfire_resting = resting_near_campfire and (self.combat.hp < self.combat.max_hp)
            self.cinder_life.update(dt)
            combat_events = self.combat.update(
                dt,
                self.player.x,
                self.player.y,
                self.player.z,
                self.active_monsters,
                self.active_world,
                currency=self.profile.currency,
                biome_id=cur_biome_upd,
                player_effects=self.player_effects,
                resting_near_campfire=resting_near_campfire,
                allow_passive_regen=(self.current_zone == "overworld"),
            )
            self.combat_vis.trigger_events(combat_events)
            self._handle_combat_events(combat_events)

            self._sync_player_weapon_grip()
            self.combat_vis.update(
                dt,
                self.elapsed,
                self.combat,
                self.active_monsters,
                self.player.x,
                self.player.y,
                self.player.z,
                self.player.facing_deg,
                show_sword=(
                    self.combat.is_weapon_visibly_drawn
                    and not self.is_profession_busy
                    and not self.player_effects.is_morphed
                ),
                first_person=False,
                show_ui=(self.show_hud and not self.show_help and not self.catch_book.is_open),
                show_health_bars=self.profile.show_enemy_health_bars,
                player_is_stopped=self.player_effects.is_stopped,
                player=self.player,
            )
            self._check_landmarks()

    def _handle_combat_events(self, combat_events):
        """Turn the frame's combat events into log lines, toasts, rewards and mercenary remarks."""
        for ev in combat_events:
            if ev.kind == "hit" and ev.message:
                self.mmo.push_combat(ev.message, rgb=(168, 224, 255))
                from assets.monsters.mercenary import is_fiend_or_alien_monster

                if is_fiend_or_alien_monster(ev.target_name):
                    self._maybe_mercenary_remark("spot_fiend_alien", chance=0.32, cooldown_s=20.0)
            elif ev.kind == "kill" and ev.message:
                self.mmo.push_combat(ev.message, rgb=(142, 242, 168))
                cur_b = (
                    dominant_biome(self.player.x, self.player.z)
                    if self.current_zone == "overworld"
                    else ("cinderstead" if self.current_zone == "cinder_city" else self.active_dungeon_theme)
                )
                if ev.target_name not in ("Metal Loot Chest", "Locked Loot Chest"):
                    self._award_monster_kill_xp(ev)
                    if cur_b in ("farshore", "savannah"):
                        self._gain_standing("hearthwind", 1, "hunted the savannah")
                    if self.current_zone == "tomb":
                        self._note_room_cleared()
                    bonus_c = self.profile.emergence.bonus_copper_for_biome(cur_b)
                    if bonus_c > 0:
                        self.profile.currency.add(bonus_c)
                        self.inventory_ui.refresh_currency()
                        self.mmo.push_combat(f"World Pulse Bounty: +{bonus_c}c!", rgb=(255, 224, 134))
                    prog_q, done_notices = self.quest_log.record_monster_defeat(
                        getattr(ev, "monster_species_id", None),
                        species_name=ev.target_name,
                        biome_id="cinder_city" if self.current_zone == "cinder_city" else cur_b,
                        amount=1,
                    )
                    if prog_q:
                        self._refresh_quest_log_ui()
                        self.persist()
                    if done_notices:
                        q = done_notices[0]
                        self.set_toast(f"Quest Complete: {q.title}! {story_quests.turn_in_verb(self.quest_log, q)} {q.turn_in_label} to turn in.", 3.6)
                else:
                    self._maybe_mercenary_remark("loot_chest", chance=0.50, cooldown_s=10.0)
            elif ev.kind == "alert" and ev.message:
                self.mmo.push_combat(ev.message, rgb=(255, 168, 106))
                if ev.monster_species_id != "merc_hedge_mage" and "fizzles" not in ev.message.lower():  # Fennick's casting flavor & fizzles are combat-log only
                    self.set_toast(ev.message, 3.0)
            if ev.kind == "player_ko":
                self._ensure_ko_ui().text = self.combat.ko_summary or f"Knocked out by {ev.target_name}!"
                self.ko_root.enabled = False  # shown by `_update_ko_sequence` once the collapse finishes
                self.mmo.push_combat(ev.message, rgb=(255, 96, 88))
            elif ev.kind == "player_hurt":
                self.mmo.push_combat(ev.message, rgb=(255, 132, 118))
            elif ev.kind == "buff":
                self.mmo.push_combat(ev.message, rgb=(255, 118, 86))
            elif ev.kind == "debuff":
                self.mmo.push_combat(ev.message, rgb=(246, 206, 108))
            elif ev.kind == "hazard":
                self.mmo.push_combat(ev.message, rgb=(192, 128, 255))
            elif ev.kind == "channel":
                self.mmo.push_combat(ev.message, rgb=(255, 232, 84))
            elif ev.kind == "nova":
                self.mmo.push_combat(ev.message, rgb=(222, 134, 255))
            elif ev.kind == "ranged_shot" and ev.message:
                self.mmo.push_combat(ev.message, rgb=(226, 214, 178))
                if self.mercenary_inv_ui.visible:
                    self.mercenary_inv_ui.refresh()
            elif ev.kind == "flee":
                self.mmo.push_combat(ev.message, rgb=(246, 214, 134))
                if getattr(ev, "is_mercy", False):
                    self._maybe_mercenary_remark("enemy_mercy", chance=0.65, cooldown_s=8.0)
                else:
                    self._maybe_mercenary_remark("enemy_flee", chance=0.60, cooldown_s=8.0)
            elif ev.kind == "merc_lay_low":
                self._maybe_mercenary_remark("town_lay_low", chance=0.85, cooldown_s=14.0)
            elif ev.kind == "merc_speak" and ev.message:
                # Combat-quirk remark from a caster mercenary (`message` is the dialogue event key).
                self._maybe_mercenary_remark(ev.message, chance=0.6, cooldown_s=25.0)
            elif ev.kind == "coin_pickup":
                self.persist()
                self.inventory_ui.refresh_currency()
                loot_label = format_copper_long(ev.damage) if ev.damage > 0 else ev.message
                self.mmo.push_combat(f"Looted {loot_label}", rgb=(255, 224, 118))
            elif ev.kind == "summon" and ev.message:
                self.mmo.push_combat(ev.message, rgb=(162, 232, 255))
                self.set_toast(ev.message, 3.2)
            elif ev.kind == "merc_died":
                if self.mercenary_inv_ui.visible:
                    self.toggle_mercenary_inventory()
                self._on_merc_fallen(self.active_mercenary)
                self.mmo.push_combat(ev.message, rgb=(255, 96, 88))
                self.set_toast(ev.message, 4.5)

    def _tick_zone(self, dt, sky):
        """Per-zone simulation, lighting and visuals for wherever the player is standing."""
        if self.current_zone == "tomb":
            self._tick_zone_tomb(dt)
        elif self.current_zone == "tavern":
            self._tick_zone_tavern(dt)
        elif self.current_zone == "library":
            self._tick_zone_library()
        elif self.current_zone == "auction_hall":
            self._tick_zone_auction_hall(dt)
        elif self.current_zone in SITE_BY_ZONE:
            self._tick_zone_shop(dt)
        elif self.current_zone == "temple":
            self._tick_zone_temple()
        elif self.current_zone == "fortress":
            self._tick_zone_fortress()
        elif self.current_zone == "castle":
            self._tick_zone_castle()
        elif self.current_zone == "cinder_city":
            self._tick_zone_cinder_city(dt)
        elif self.current_zone == "bell_shrine":
            self._tick_zone_bell_shrine(dt)
        else:
            self._tick_zone_overworld(dt, sky)

    def _tick_zone_bell_shrine(self, dt):
        """Frame update while the player is in the bell shrine."""
        from ursina import scene as u_scene

        arrived = self.bell_shrine_data.tick_elevator(dt)
        if arrived == "arrived_lower":
            self.set_toast("Arrived in the Sunken Undercroft — deep beneath Lantern Fen.", 3.6)
        elif arrived == "arrived_upper":
            self.set_toast("Returned to the Sunken Bell-Shrine Belfry.", 3.0)

        if self.bell_shrine_data.is_riding_elevator:
            self.bell_shrine_data.elevator_platform.keep_passengers_aboard(
                player=self.player,
                companions=self.active_monsters,
            )
            u_scene.fog_color = color.rgb32(10, 14, 12)
            u_scene.fog_density = 0.055
            self.atmo.sun_light.color = color.rgb32(72, 92, 82)
            self.atmo.ambient_light.color = color.rgb32(34, 44, 38)
        elif self.bell_shrine_data.level == "lower":
            u_scene.fog_color = color.rgb32(10, 18, 18)
            u_scene.fog_density = 0.036
            self.atmo.sun_light.color = color.rgb32(76, 108, 102)
            self.atmo.ambient_light.color = color.rgb32(38, 52, 50)
        else:
            u_scene.fog_color = color.rgb32(14, 20, 16)
            u_scene.fog_density = 0.032
            self.atmo.sun_light.color = color.rgb32(96, 114, 98)
            self.atmo.ambient_light.color = color.rgb32(48, 58, 48)
        self.bell_shrine_scene.update(dt, self.elapsed)
        ui_ok = self.is_hud_unobstructed
        self.mmo_vis.update_chat_only(show_chat=ui_ok, time_s=self.elapsed)

    def _tick_zone_castle(self):
        """Frame update while the player is in the castle."""
        from ursina import scene as u_scene

        u_scene.fog_density = 0.0
        profile = self.castle_data.light_profile(self.player.x, self.player.z)
        sun_rgb, amb_rgb = {
            "dark": ((92, 86, 110), (46, 44, 58)),
            "warm": ((244, 212, 168), (150, 124, 98)),
        }.get(profile, ((216, 210, 200), (128, 126, 134)))
        self.atmo.sun_light.color = color.rgb32(*sun_rgb)
        self.atmo.ambient_light.color = color.rgb32(*amb_rgb)
        room_lbl = self.castle_data.room_label(self.player.x, self.player.z)
        if room_lbl and room_lbl != self._castle_room_lbl:
            if self._castle_room_lbl:
                self.set_toast(room_lbl, 2.0)
            self._castle_room_lbl = room_lbl
        ui_ok = self.is_hud_unobstructed
        if self.castle_scene is not None:
            self.castle_scene.update(self.elapsed, show_ui=ui_ok and not self.inventory_ui.is_open and not self.castle_court_ui.is_open)
        self.mmo_vis.update_chat_only(show_chat=ui_ok)

    def _tick_zone_cinder_city(self, dt: float) -> None:
        """Frame update while exploring Old Cinderstead — The Cursed Ward (outdoor cursed city dungeon)."""
        from ursina import scene as u_scene

        # Eerie twilight comet-lit outdoor sky + subtle ashen-emerald fog
        u_scene.fog_color = color.rgb32(22, 32, 28)
        u_scene.fog_density = 0.011
        self.atmo.sun_light.color = color.rgb32(168, 206, 178)
        self.atmo.ambient_light.color = color.rgb32(94, 114, 102)

        self.cinder_city_data.reveal_around(self.player.x, self.player.z)
        dist_lbl = self.cinder_city_data.district_label(self.player.x, self.player.z)
        if dist_lbl and dist_lbl != self._cinder_city_district_lbl:
            if self._cinder_city_district_lbl:
                self.set_toast(dist_lbl, 2.4)
            self._cinder_city_district_lbl = dist_lbl

        sc = self.cinder_city_scene
        if sc is not None:
            sc.update(
                dt, self.elapsed, self.player.x, self.player.y, self.player.z, show_ui=self.is_hud_unobstructed,
            )
        ui_ok = self.is_hud_unobstructed
        self.mmo_vis.update_chat_only(show_chat=ui_ok)

    def _tick_zone_fortress(self):
        """Frame update while the player is in the fortress."""
        self._apply_zone_static_lighting()
        _fence_open = self.profile.emergence.black_market.is_open(self.time_of_day)
        self.fortress_data.fence_open = _fence_open
        _fs = self.fortress_scene
        if _fs is not None:
            _fs.set_fence_open(_fence_open)
        ui_ok = self.is_hud_unobstructed
        self.mmo_vis.update_chat_only(show_chat=(ui_ok and not self.fortress_notes_ui.is_open))

    def _tick_zone_temple(self):
        """Frame update while the player is in the temple."""
        self._apply_zone_static_lighting()
        self.temple_scene.update(
            self.elapsed,
            time_of_day=self.time_of_day,
            show_ui=(not self.cleric_dialog_ui.is_open and not self.inventory_ui.is_open),
        )
        ui_ok = self.is_hud_unobstructed
        self.mmo_vis.update_chat_only(show_chat=(ui_ok and not self.cleric_dialog_ui.is_open))

    def _tick_zone_shop(self, dt):
        """Frame update while the player is in the shop."""
        self._apply_zone_static_lighting()
        _shop_scene = self.zones.get_scene(self.current_zone, create=False)
        if _shop_scene is not None:
            _shop_scene.update(
                self.elapsed,
                time_of_day=self.time_of_day,
                show_ui=(not self.merchant_shop_ui.is_open and not self.merchant_dialog_ui.is_open
                         and not self.npc_menu_ui.is_open and not self.inventory_ui.is_open
                         and not self.holdings_ui.is_open),
                dt=dt,
            )
        ui_ok = self.is_hud_unobstructed
        self.mmo_vis.update_chat_only(show_chat=ui_ok)

    def _tick_zone_auction_hall(self, dt):
        """Frame update while the player is in the auction hall."""
        self._apply_zone_static_lighting()
        self.auction_hall_scene.update(
            self.elapsed,
            time_of_day=self.time_of_day,
            show_ui=(not self.auction_ui.is_open and not self.npc_menu_ui.is_open and not self.inventory_ui.is_open),
            auction=self.profile.emergence.item_market.auction,
            dt=dt,
        )
        ui_ok = self.is_hud_unobstructed
        self.mmo_vis.update_chat_only(show_chat=(ui_ok and not self.auction_ui.is_open))

    def _tick_zone_library(self):
        """Frame update while the player is in the library."""
        self._apply_zone_static_lighting()
        self.library_scene.update(
            self.elapsed,
            time_of_day=self.time_of_day,
            show_ui=(not self.history_book_ui.is_open and not self.inventory_ui.is_open),
        )
        self.history_book_ui.update()
        ui_ok = self.is_hud_unobstructed
        self.mmo_vis.update_chat_only(show_chat=(ui_ok and not self.history_book_ui.is_open))

    def _tick_zone_tavern(self, dt):
        """Frame update while the player is in the tavern."""
        if self.tavern_bar.is_active:
            self.tavern_bar.update(dt)
            if self.tavern_bar_vis is not None:
                self.tavern_bar_vis.update(dt, self.tavern_bar)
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
        if self._is_tavern_cards_active() and self.tavern_cards_vis is not None:
            self.tavern_cards_vis.update(dt)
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
            player_weapon_drawn=self.combat.is_weapon_visibly_drawn,
        )
        for npc, line in spoken:
            is_econ = npc.role == "visitor" and bool(getattr(npc, "last_line_is_economy", False))
            self.mmo.push_dialogue(
                npc.name,
                "Tavern",
                line,
                rgb=None if is_econ else (248, 226, 168),
                is_economy=is_econ,
            )
        ui_ok = self.is_hud_unobstructed
        self.tavern_scene.update(
            dt,
            self.elapsed,
            self.atmo.sun_light,
            self.atmo.ambient_light,
            show_ui=ui_ok,
            player_y=self.player.y,
            time_of_day=self.time_of_day,
        )
        self.mmo_vis.update_chat_only(
            show_chat=(
                ui_ok
                and not self.tavern_dice.is_active
                and not self._is_tavern_cards_active()
                and not self.tavern_darts.is_active
            )
        )

    def _tick_zone_tomb(self, dt):
        """Frame update while the player is in the tomb."""
        self.tomb_scene.update(self.elapsed, self.atmo.sun_light, self.atmo.ambient_light, mining_session=self.mining)
        self.tomb_scene.update_cutaway(
            self.cam_rig.yaw_deg, (camera.x, camera.z), (self.player.x, self.player.z), dt=dt
        )
        self.mmo_vis.update_chat_only(
            show_chat=(self.is_hud_unobstructed)
        )

    def _tick_zone_overworld(self, dt, sky):
        """Ecology, props, townsfolk, wandering explorers and the Blood Moon outdoors."""
        # Dusk/Night 'Toll of the Greenwood' encounter near passive Forestmen when carrying >= 30c
        if (
            (self.time_of_day >= 18.0 or self.time_of_day < 6.0)
            and self.elapsed >= self._last_toll_until
            and self.profile.currency.total_copper >= 30
            and not self.forestman_toll_ui.is_open
            and not self._is_tavern_cards_active()
            and not self.show_help
            and not self.full_map.is_open
            and not self.inventory_ui.is_open
            and dominant_biome(self.player.x, self.player.z) == "dark_forest"
        ):
            for fm in self.world_data.monsters:
                if fm.alive and not fm.engaged and fm.species_id == "forestman":
                    if math.hypot(fm.x - self.player.x, fm.z - self.player.z) <= 5.2:
                        self._last_toll_until = self.elapsed + 240.0
                        self._toll_demander_id = fm.id
                        self.forestman_toll_ui.open()
                        break

        ppos = (self.player.x, self.player.z)
        self.profile.emergence.tick_ecology_spawns(
            dt, self.world_data.monsters, self._ecology_respawn, avoid=ppos,
        )
        self._far_life_timer -= dt
        if self._far_life_timer <= 0.0:
            self._far_life_timer = 2.0
            from core.far_shore_life import sync_wildlife
            from world.overworld_data import sample_terrain_height

            sync_wildlife(
                self.world_data.monsters, self.profile.emergence.far_shore_sim, *ppos, sample_terrain_height
            )
            self.profile.emergence.world_scars.thin_out_nodes(
                self.world_data.herb_nodes, self.world_data.ore_deposits, self.profile.emergence.ecology, *ppos
            )
        self.profile.emergence.tick_local_ecosystem(
            dt,
            self.player.x,
            self.player.z,
            self.world_data.monsters,
            campfires=self.world_data.campfires,
            phase_name=sky.phase_name,
        )
        self._apply_season()
        self.world_scene.update(
            dt,
            self.elapsed,
            sky=sky,
            mining_session=self.mining,
            player_pos=ppos,
            show_npc_ui=(
                not self.merchant_dialog_ui.is_open
                and not self.merchant_shop_ui.is_open
                and not self.inventory_ui.is_open
                and not self._is_tavern_cards_active()
            ),
            view_scale=1.0 / min(1.0, max(self.cam_rig.MIN_ZOOM, self.cam_rig.zoom)),
        )
        if self._is_tavern_cards_active() and self.tavern_cards_vis is not None:
            self.tavern_cards_vis.update(dt)
        em = self.profile.emergence
        self.living_marks.update(
            dt, self.elapsed, *ppos, scars=em.world_scars.scars, festival_id=em.festivals.active_festival_id,
            fronts=em.weather_fronts, snowing=dominant_biome(*ppos) in ("alpine", "taiga"),
        )
        self.cinder_marks.update(dt, *ppos, em.cinder_wards, wyrd_sight=self.cinder_life.wyrd_sight)
        suppress_vchat = (
            self.merchant_dialog_ui.is_open
            or self.merchant_shop_ui.is_open
            or self.inn_lodging_ui.is_open
            or self.forestman_toll_ui.is_open
            or any(m.engaged and m.alive for m in self.world_data.monsters)
        )
        self.mmo.update(
            dt,
            self.player.x,
            self.player.z,
            sky.phase_name,
            local_is_fishing=(self.fishing.state != FishingSession.IDLE),
            suppress_virtual_chat=suppress_vchat,
        )
        # Keep the seated overworld card opponent squarely facing the board & player
        if self._is_tavern_cards_active() and self._overworld_cards_explorer is not None and self.tavern_cards_vis is not None:
            opp_sp = self._overworld_cards_explorer[0]
            opp_sp.facing_deg = 180.0 if self.tavern_cards_vis.player_side == -1 else 0.0
            opp_sp.active_emote = "sit"
            opp_sp.sit_progress = 1.0
            opp_sp.speed_ratio = 0.0
        self._update_supply_wagons()
        self._update_warhost()
        self._update_host_fleet(dt)
        self._update_strongholds(dt)
        if self.current_zone == "overworld":
            self._update_blood_moon(dt)
            self._update_frontier_outposts(dt)
            self._fort_crew.update(dt, self.profile.emergence.frontier_outposts, ppos[0], ppos[-1], self.time_of_day)
        elif self.mmo.crew:
            self._fort_crew.clear()
        self.mmo_vis.update(
            self.elapsed,
            ui_visible=(self.is_hud_unobstructed),
            player_pos=ppos,
        )
        # Artificially clear bystanders & stow the opponent's weapon around the makeshift card table
        if self._is_tavern_cards_active() and self.tavern_cards_vis is not None:
            tx = self.tavern_cards_vis.table_x
            tz = self.tavern_cards_vis.table_z
            opp_sp = self._overworld_cards_explorer[0] if self._overworld_cards_explorer is not None else None
            for w in self.mmo_vis.wanderers:
                if w.sp is opp_sp:
                    w._set_weapons_visible(False)
                elif (w.sp.x - tx) ** 2 + (w.sp.z - tz) ** 2 < 36.0:
                    w.root.enabled = False
                    w.shadow.enabled = False
                    w.fish_root.enabled = False
            for nvis in getattr(self.world_scene, "_overworld_npc_visuals", ()):
                npc = getattr(nvis, "npc", None)
                if npc is not None and npc is not opp_sp and (npc.x - tx) ** 2 + (npc.z - tz) ** 2 < 36.0:
                    if getattr(nvis, "root", None) is not None and nvis.root.enabled:
                        nvis.root.enabled = False
                        self._overworld_cards_hidden_npcs.append(nvis)

    def _tick_player_effects(self, dt):
        """Advance spell effects and draw their aura, candlelight and buff bar."""
        # Tick active player spell effects (Bless, Regen, etc.), orbiting aura FX, & bottom-of-screen Buff Bar HUD
        regen_hp, expired_spells = self.player_effects.tick(dt)
        if expired_spells:
            self._sync_character_stats()
        if regen_hp > 0 and self.combat.hp > 0:
            self.combat.hp = min(self.combat.max_hp, self.combat.hp + regen_hp)
        drain_hp = self.player_effects.last_drain_hp
        if drain_hp > 0 and self.combat.hp > 1:  # potion poison never kills outright
            self.combat.hp = max(1, self.combat.hp - drain_hp)
        for exp_name in expired_spells:
            self.set_toast(f"{exp_name} has worn off.", 2.6)
        show_buff_hud = (
            self.show_hud
            and not self.show_help
            and not self.catch_book.is_open
            and not self.full_map.is_open
            and not self.history_book_ui.is_open
            and not self.spellbook_ui.is_open
            and not self.card_game_ui.is_open
            and not self._is_tavern_cards_active()
            and not self.war_table_ui.is_open
        )
        bx_a, by_a = self.health_bar_ui.buff_anchor
        bar = self.spell_bar_ui
        bar.update(
            self.profile.action_bar,
            self.profile.spellbook,
            self.player_stats.magic,
            inventory=self.profile.inventory,
            cooldown_left=self.player_effects.cooldown_remaining,
            show_hud=(self.show_hud and not self.show_help and not self.catch_book.is_open
                      and not self.full_map.is_open and not self.history_book_ui.is_open
                      and not self.card_game_ui.is_open and not self._is_tavern_cards_active()
                      and not self.war_table_ui.is_open),
        )
        # buffs sit above the action bar while it is in their usual spot over the health bar
        if bar.visible and abs(bar.root.x - bx_a) < PANEL_W * 0.5 + 0.12 and abs(bar.root.y - by_a) < 0.06:
            by_a = bar.top + 0.03
        self.buff_bar_ui.update(self.player_effects, show_hud=show_buff_hud, anchor_x=bx_a, anchor_y=by_a)
        self.player_aura_vis.update(
            self.player_effects,
            self.player.x,
            self.player.y,
            self.player.z,
            self.elapsed,
            visible=(not self.catch_book.is_open and not self.full_map.is_open),
        )
        self.candlelight_vis.update(
            self.player_effects,
            self.player.x,
            self.player.y,
            self.player.z,
            self.player.facing_deg,
            self.elapsed,
            visible=(not self.catch_book.is_open and not self.full_map.is_open),
        )

    def _tick_hud(self, dt, sky):
        """Status line, health bars, minimaps, toast, contextual hint and open windows."""
        want_hud = (
            self.show_hud
            and not self.catch_book.is_open
            and not self.card_game_ui.is_open
            and not self._is_tavern_cards_active()
        )
        if self.hud_root.enabled != want_hud:
            self.hud_root.enabled = want_hud
        if self._is_tavern_cards_active() and self.elapsed < self.toast_until:
            self.toast_until += dt  # the HUD is hidden at the card table: hold the message until the player stands up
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
                if self.current_zone not in ("overworld", "tomb", "cinder_city") and self.full_map.is_open:
                    sx, sy, sz, _, _ = self._overworld_map_coords()
                else:
                    sx, sy, sz = self.player.x, self.player.y, self.player.z
                self._status_line = (
                    f"{time_part} · {self.fps_ema:.0f} FPS · "
                    f"({int(round(sx))}, {int(round(sy))}, {int(round(sz))})"
                )

            if self.show_hud:
                self.health_bar_ui.update(
                    self.combat.hp,
                    self.combat.max_hp,
                    rested=(self.elapsed < self.well_rested_until),
                )
            _merc_hud = self.is_hud_unobstructed
            if self._errand is not None and self.active_mercenary is None:
                self.merc_health_bar_ui.update_errand(self._errand, show_hud=_merc_hud)
            else:
                self.merc_health_bar_ui.update_mercenary(self.active_mercenary, show_hud=_merc_hud)
            _sum_hud = self.is_hud_unobstructed
            _sx, _sy = self.merc_health_bar_ui.buff_anchor
            self.summon_buff_bars_ui.update(
                [
                    m for m in self.active_monsters
                    if m.is_summoned and m.is_player_ally and m is not self.active_mercenary
                ],
                show_hud=_sum_hud,
                anchor_x=_sx,
                anchor_y=_sy + 0.09,
            )

            # Sporadic (every 3s) check to persist moved HUD panes only when actually relocated
            self._hud_pos_check_accum += dt
            if self._hud_pos_check_accum >= 3.0:
                self._hud_pos_check_accum = 0.0
                if self._capture_hud_positions():
                    self.persist()

            if self.full_map.is_open:
                self.full_map.update_status(self._status_line)

            show_tomb_map = self.show_hud and self.current_zone == "tomb" and not self.show_help and not self.full_map.is_open and self.tomb_map_mode == "minimap"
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

            show_cc_mini = (
                self.show_hud
                and self.current_zone == "cinder_city"
                and self.cinder_city_map_mode == "minimap"
                and not self.show_help
                and not self.full_map.is_open
            )
            self.cinder_city_minimap.set_visible(show_cc_mini)
            if show_cc_mini:
                self.cinder_city_minimap.update(
                    self.cinder_city_data,
                    self.player.x,
                    self.player.z,
                    self.player.facing_deg,
                    status_line=self._status_line,
                )

            show_clock = (
                self.show_hud
                and getattr(self, self._map_mode_attr) == "clock"
                and not self.show_help
                and not self.full_map.is_open
            )
            self.indoor_clock.set_visible(show_clock)
            if show_clock:
                self.indoor_clock.update(
                    self._map_location_name(),
                    _format_clock(self.time_of_day),
                    sky.phase_name,
                    blood_moon=bool(self.profile.emergence.blood_moon.active),
                )

            # Toast banner (fishing/mining wait & bite/strike prompts stay invisible)
            if self.elapsed < self.toast_until and self.banner_text.text:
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
                    self._set_hint_label(h_lbl)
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
                first_person=False,
            )
            had_inv_sel = bool(
                self.inventory_ui.selected_slot is not None
                or self.inventory_ui._drag_started
                or self.split_modal.is_open
                or self.discard_modal.is_open
                or self.mercenary_inv_ui.selected_slot is not None
                or self.pending_split is not None
            )
            self.split_modal.update(dt)
            self.discard_modal.update(dt)
            self.story_note_ui.update()
            self.letter_ui.update()
            self.almanac_ui.update()
            self.side_job_modal.update(dt)
            self.disenchant_modal.update(dt)
            self.inventory_ui.update(dt)
            self.cooking_ui.update(dt)
            self.mercenary_inv_ui.update(dt)
            self.merchant_shop_ui.update(dt, block_buy_clicks=had_inv_sel)
            if self.explorer_menu_ui.is_open:
                sp = self.explorer_menu_ui.target
                if (
                    self.current_zone != "overworld"
                    or sp is None
                    or math.hypot(sp.x - self.player.x, sp.z - self.player.z) > EXPLORER_INTERACT_RADIUS + 2.0
                ):
                    self.explorer_menu_ui.close()
                else:
                    self.explorer_menu_ui.update_anchor()
            for _ctx_menu in (self.merchant_dialog_ui, self.cleric_dialog_ui, self.npc_menu_ui):
                if _ctx_menu.is_open:
                    _tgt = _ctx_menu.target
                    if _tgt is not None and math.hypot(float(_tgt.x) - self.player.x, float(_tgt.z) - self.player.z) > 7.5:
                        _ctx_menu.close()
                    else:
                        _ctx_menu.update_anchor()
            if self.explorer_trade_ui.is_open:
                self.explorer_trade_ui.update()
                sess = self.explorer_trade_ui.session
                if sess is not None and sess.explorer is not None:
                    sess.explorer.interact_hold_until = self.mmo.elapsed + 2.0
            if self.current_zone != "overworld":
                self.world_scene.set_npc_ui_enabled(False)


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="mesa-adventure",
        description="Blocky low-poly GPU-accelerated 3D exploration, fishing, mining & tomb sandbox built with Ursina.",
    )
    p.add_argument(
        "--biome",
        choices=("mesa", "valley", "alpine", "taiga", "prairie", "dwarven", "fen", "badlands", "coast", "hollow", "caldera", "dark_forest", "crownwatch", "cinderstead", "farshore", "flats"),
        default="valley",
    )
    p.add_argument("--time", type=float, default=None, help="Starting 24h clock time (default: the saved hour, else 17.5 = Mesa Sunset)")
    p.add_argument("--season", choices=("spring", "summer", "autumn", "winter"), default=None, help="Preview a season's look (the calendar is unchanged)")
    p.add_argument("--camera", choices=("isometric",), default="isometric", help="Camera is isometric-only (kept for CLI compatibility)")
    p.add_argument("--tomb", action="store_true", help="Launch directly inside the 25-room Sunken Sun Tomb")
    p.add_argument("--caverns", action="store_true", help="Launch directly inside the 25-room Echoing Caverns")
    p.add_argument("--ossuary", action="store_true", help="Launch directly inside the 25-room The Ossuary")
    p.add_argument("--fane", action="store_true", help="Launch directly inside the 25-room Desecrated Fane")
    p.add_argument("--keep", action="store_true", help="Launch directly inside the 25-room Shattered Keep")
    p.add_argument("--grotto", action="store_true", help="Launch directly inside the 25-room Smuggler's Grotto")
    p.add_argument("--sanctum", action="store_true", help="Launch directly inside the 25-room Sporecap Sanctum")
    p.add_argument("--tavern", action="store_true", help="Launch directly inside The Pinecrest Inn tavern")
    p.add_argument("--cinder-city", action="store_true", help="Launch directly inside Old Cinderstead — The Cursed Ward")
    p.add_argument("--tomb-seed", type=int, default=None, help="Optional RNG seed for the 25-room roguelike tomb layout")
    p.add_argument("--catch-book", action="store_true", help="Open directly in the 3D Catch Book")
    p.add_argument("--no-save", action="store_true", help="Do not load or overwrite save.json")
    return p


def app_icon_filename() -> str:
    """Panda3D-style path of the window icon (redraw it with `tools/make_app_icon.py`)."""
    from panda3d.core import Filename

    icon_path = Path(__file__).resolve().parent / "assets" / "app_icon" / "mesa_adventure.ico"
    return Filename.from_os_specific(str(icon_path)).get_fullpath()


def configure_ursina_environment() -> None:
    """Point Ursina's asset folder at `assets/` (never repo root with `.venv`/`.git`) and install runtime fixes."""
    application.asset_folder = Path(__file__).resolve().parent / "assets"
    install_texture_del_fix()


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    configure_ursina_environment()
    app = Ursina(
        title="mesa-adventure — Blocky 3D Exploration Sandbox",
        icon=app_icon_filename(),
        size=(1280, 720),
        borderless=False,
        development_mode=False,
        vsync=True,
    )
    # Suppress OS key-repeat (`buttonHold`) traversals for held modifier keys (Ctrl/Shift/Alt)
    # so holding Ctrl to aim staff/wand spells or Shift to sprint never floods `scene.entities`.
    _orig_input_hold = app.input_hold
    _ignored_hold_keys = frozenset(
        {"lcontrol", "rcontrol", "control", "lshift", "rshift", "shift", "lalt", "ralt", "alt"}
    )

    def _filtered_input_hold(key, is_raw=False):
        if key in _ignored_hold_keys:
            return
        _orig_input_hold(key, is_raw)

    app.input_hold = _filtered_input_hold
    app.accept("buttonHold", _filtered_input_hold)
    # Ursina also binds `raw-<key>-repeat` -> the ORIGINAL input_hold in its constructor, which the
    # wrapper above never intercepts; drop those for modifiers so a held Shift/Ctrl stays free.
    for _mod_key in _ignored_hold_keys:
        app.ignore(f"raw-{_mod_key}-repeat")
    window.exit_button.visible = False
    window.fps_counter.enabled = False
    window.entity_counter.enabled = False
    window.collider_counter.enabled = False

    install_ui_font()

    game = MesaUrsinaApp(args)

    globals()["update"] = game.update
    globals()["input"] = game.handle_input

    app.run()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
