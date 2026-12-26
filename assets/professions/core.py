"""Modular, engine-agnostic profession & Catch Book framework for mesa-adventure.

Future discovery professions (Foraging, Rockhounding, Birdwatching, etc.) plug into
this same XP curve, SpecimenRecord schema, and JSON PlayerProfile persistence layer.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from core.far_shore import FarShoreState, deliver_chart
from core.currency import Currency
from core.economy import ECONOMY_VERSION, NPC_PURSE_SCALE, migrate_legacy_inventory
from core.emergence import EmergenceManager
from core.quests import QuestLog
from core.action_bar import ActionBar
from core.card_collection import CardCollection
from core.spellbook import Spellbook
from core.inventory import Inventory, default_starter_inventory
from core.leveling import (
    LEGACY_SAVE_START_LEVEL,
    MAX_LEVEL,
    MIN_LEVEL,
    LevelUpResult,
    xp_needed_for_next_level,
)
from core.stats import STAT_KEYS

CAMP_EXPIRE_GAME_HOURS: float = 6.0
CAMP_ATTEND_RADIUS: float = 18.0


RARITY_ORDER = ("common", "uncommon", "rare", "mythic")

# Alchemy luck potions add to every gathering profession's shiny chance; the app installs a provider (None = no bonus).
_SHINY_BONUS_PROVIDER = None


def _new_pond() -> Any:
    from core.fish_pond import FishPond  # late: fish_pond imports this module

    return FishPond()


def _new_garden() -> Any:
    from core.garden_plot import GardenPlot  # late: garden_plot imports this module

    return GardenPlot()


def set_shiny_bonus_provider(fn) -> None:
    global _SHINY_BONUS_PROVIDER
    _SHINY_BONUS_PROVIDER = fn


def shiny_bonus_now() -> float:
    """Extra shiny chance from active potions (0.0 when none or no provider installed)."""
    return max(0.0, float(_SHINY_BONUS_PROVIDER())) if _SHINY_BONUS_PROVIDER is not None else 0.0

RARITY_LABELS = {
    "common": "COMMON",
    "uncommon": "UNCOMMON",
    "rare": "RARE",
    "mythic": "MYTHIC",
}

RARITY_RGB: dict[str, tuple[int, int, int]] = {
    "common": (204, 214, 228),
    "uncommon": (98, 228, 148),
    "rare": (108, 188, 255),
    "mythic": (238, 136, 255),
}

RARITY_XP: dict[str, int] = {
    "common": 25,
    "uncommon": 55,
    "rare": 120,
    "mythic": 260,
}


def xp_for_next_level(level: int) -> int:
    """Smooth RPG-style XP requirement to advance from `level` -> `level + 1`."""
    return int(90 + (level - 1) * 65 + ((level - 1) ** 2) * 20)


@dataclass
class ProfessionProgress:
    """Tracks XP, level, and total discoveries for any modular profession."""

    name: str
    level: int = 1
    xp: int = 0
    total_catches: int = 0
    shiny_catches: int = 0

    @property
    def next_level_xp(self) -> int:
        return xp_for_next_level(self.level)

    def add_xp(self, amount: int) -> bool:
        """Grant XP and return True if the player leveled up."""
        self.xp += max(0, int(amount))
        leveled = False
        while self.xp >= self.next_level_xp:
            self.xp -= self.next_level_xp
            self.level += 1
            leveled = True
        return leveled

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "level": self.level,
            "xp": self.xp,
            "total_catches": self.total_catches,
            "shiny_catches": self.shiny_catches,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any], default_name: str) -> ProfessionProgress:
        return cls(
            name=str(data.get("name", default_name)),
            level=max(1, int(data.get("level", 1))),
            xp=max(0, int(data.get("xp", 0))),
            total_catches=max(0, int(data.get("total_catches", 0))),
            shiny_catches=max(0, int(data.get("shiny_catches", 0))),
        )


@dataclass
class SpecimenRecord:
    """Persistent Catch Book record for one discoverable species."""

    species_id: str
    count: int = 0
    shiny_count: int = 0
    best_cm: float = 0.0
    first_biome: str = ""

    @property
    def discovered(self) -> bool:
        return self.count > 0

    @property
    def has_shiny(self) -> bool:
        return self.shiny_count > 0

    @property
    def best_metric(self) -> float:
        """Unit-agnostic best specimen metric (cm / ct / g / HP / s), persisted as `best_cm` for save compatibility."""
        return self.best_cm

    @best_metric.setter
    def best_metric(self, val: float) -> None:
        self.best_cm = float(val)

    def record_catch(self, size_cm: float, is_shiny: bool, biome: str) -> tuple[bool, bool]:
        """Record a catch and return (is_new_species, is_new_record)."""
        is_new = self.count == 0
        is_pb = size_cm > self.best_cm and not is_new
        self.count += 1
        if is_shiny:
            self.shiny_count += 1
        if size_cm > self.best_cm:
            self.best_cm = round(size_cm, 1)
        if not self.first_biome:
            self.first_biome = biome
        return is_new, is_pb

    def to_dict(self) -> dict[str, Any]:
        return {
            "species_id": self.species_id,
            "count": self.count,
            "shiny_count": self.shiny_count,
            "best_cm": self.best_cm,
            "first_biome": self.first_biome,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> SpecimenRecord:
        return cls(
            species_id=str(data.get("species_id", "")),
            count=max(0, int(data.get("count", 0))),
            shiny_count=max(0, int(data.get("shiny_count", 0))),
            best_cm=max(0.0, float(data.get("best_cm", 0.0))),
            first_biome=str(data.get("first_biome", "")),
        )


@dataclass
class PlayerProfile:
    """Top-level persistent player progression across landmarks, camps, and all professions."""

    discovered_landmarks: set[str] = field(default_factory=set)
    professions: dict[str, ProfessionProgress] = field(default_factory=dict)
    catalog: dict[str, SpecimenRecord] = field(default_factory=dict)
    player_camps: list[dict[str, float]] = field(default_factory=list)
    inventory: Inventory = field(default_factory=default_starter_inventory)
    currency: Currency = field(default_factory=Currency)
    show_enemy_health_bars: bool = False
    sun_shadows: bool = True
    load_warning: str = field(default="", compare=False)   # not saved: why this profile is a fresh fallback
    save_blocked: bool = field(default=False, compare=False)  # not saved: never overwrite an unbacked-up save
    hud_positions: dict[str, tuple[float, float]] = field(default_factory=dict)
    owned_tavern_room: int | None = None
    rented_tavern_room: int | None = None
    rented_tavern_hours_remaining: float = 0.0
    inn_stash: Inventory = field(default_factory=Inventory)
    no_vacancy_hours_remaining: float = 0.0
    emergence: EmergenceManager = field(default_factory=EmergenceManager)
    far_shore: FarShoreState = field(default_factory=FarShoreState)  # `core.far_shore` (lost chart, voyage)
    quest_log: QuestLog = field(default_factory=QuestLog)
    world_history: dict[str, Any] = field(default_factory=dict)  # `core.history.WorldHistory.to_dict()`
    npc_purses: dict[str, int] = field(default_factory=dict)
    mercenary_data: dict[str, Any] | None = None
    spellbook: Spellbook = field(default_factory=Spellbook)  # learned spells (`core.spellbook`)
    action_bar: ActionBar = field(default_factory=ActionBar)
    card_collection: CardCollection = field(default_factory=CardCollection)  # Bestiary Card Binder
    garden: Any = field(default_factory=lambda: _new_garden())  # `core.garden_plot` (Bramwell's bed)
    pond: Any = field(default_factory=lambda: _new_pond())  # `core.fish_pond`
    merc_errand: dict[str, Any] | None = None  # `core.merc_errand.MercErrand.to_dict()` while the merc is away
    merc_wage_hours_left: float | None = None  # in-game hours until the next weekly wage (`core.merc_wages`)
    merc_roster: dict[str, dict[str, Any]] = field(default_factory=dict)  # `core.merc_roster` (levels/gear/fallen)
    active_pet: str = ""  # `core.pets` cosmetic familiar currently following the player ("" = none)
    pets_discovered: set[str] = field(default_factory=set)  # pet ids ever summoned (Catch Book Menagerie tab)
    level: int = MIN_LEVEL
    xp: int = 0
    unspent_stat_points: int = 0
    allocated_stats: dict[str, int] = field(default_factory=lambda: {k: 0 for k in STAT_KEYS})

    def __post_init__(self) -> None:
        self.bind_requirements()

    def bind_requirements(self) -> None:
        """Make equipping into `self.inventory` honour item level/stat requirements for this character."""
        self.inventory.requirement_provider = lambda: (self.level, self.allocated_stats)

    def add_xp(self, amount: int) -> LevelUpResult:
        """Grant `amount` experience points (including 0) and apply any resulting level-ups."""
        gained = max(0, int(amount))
        old_level = self.level
        if self.level >= MAX_LEVEL:
            self.level = MAX_LEVEL
            self.xp = 0
            return LevelUpResult(
                xp_gained=0,
                levels_gained=0,
                old_level=old_level,
                new_level=self.level,
                current_xp=0,
                next_level_xp=0,
            )

        self.xp = max(0, int(self.xp)) + gained
        levels_gained = 0
        while self.level < MAX_LEVEL:
            req = xp_needed_for_next_level(self.level)
            if req <= 0 or self.xp < req:
                break
            self.xp -= req
            self.level += 1
            self.unspent_stat_points += 1
            levels_gained += 1

        if self.level >= MAX_LEVEL:
            self.level = MAX_LEVEL
            self.xp = 0

        return LevelUpResult(
            xp_gained=gained,
            levels_gained=levels_gained,
            old_level=old_level,
            new_level=self.level,
            current_xp=self.xp,
            next_level_xp=xp_needed_for_next_level(self.level),
        )

    def spend_stat_point(self, stat_key: str) -> bool:
        """Permanently spend 1 unspent stat point on `stat_key` (`strength`|`dexterity`|`magic`|`vitality`)."""
        key = str(stat_key or "").strip().lower()
        if key not in STAT_KEYS or self.unspent_stat_points <= 0:
            return False
        self.unspent_stat_points -= 1
        self.allocated_stats[key] = max(0, int(self.allocated_stats.get(key, 0))) + 1
        return True

    def get_profession(self, key: str) -> ProfessionProgress:
        if key not in self.professions:
            self.professions[key] = ProfessionProgress(name=key)
        return self.professions[key]

    def get_record(self, species_id: str) -> SpecimenRecord:
        if species_id not in self.catalog:
            self.catalog[species_id] = SpecimenRecord(species_id=species_id)
        return self.catalog[species_id]

    def tick_camps(
        self,
        dt_game_hours: float,
        player_x: float,
        player_z: float,
        in_overworld: bool = True,
    ) -> list[dict[str, float]]:
        """Advance unattended in-game hours on player camps; expire any left alone >= 6 game hours."""
        if not self.player_camps or dt_game_hours <= 0.0:
            return []

        attend_r2 = CAMP_ATTEND_RADIUS * CAMP_ATTEND_RADIUS
        surviving: list[dict[str, float]] = []
        expired: list[dict[str, float]] = []

        for camp in self.player_camps:
            dx = player_x - camp["x"]
            dz = player_z - camp["z"]
            if in_overworld and (dx * dx + dz * dz) <= attend_r2:
                camp["unattended_hours"] = 0.0
                surviving.append(camp)
            else:
                uh = float(camp.get("unattended_hours", 0.0)) + dt_game_hours
                camp["unattended_hours"] = round(uh, 4)
                if uh >= CAMP_EXPIRE_GAME_HOURS:
                    expired.append(camp)
                else:
                    surviving.append(camp)

        if expired:
            self.player_camps = surviving
        return expired

    def to_dict(self) -> dict[str, Any]:
        return {
            "version": 1,
            "discovered_landmarks": sorted(self.discovered_landmarks),
            "professions": {k: v.to_dict() for k, v in self.professions.items()},
            "catalog": {k: v.to_dict() for k, v in self.catalog.items() if v.discovered},
            "player_camps": list(self.player_camps),
            "inventory": self.inventory.to_dict(),
            "currency": self.currency.to_dict(),
            "show_enemy_health_bars": bool(self.show_enemy_health_bars),
            "sun_shadows": bool(self.sun_shadows),
            "hud_positions": {
                str(k): [round(float(v[0]), 4), round(float(v[1]), 4)]
                for k, v in self.hud_positions.items()
                if isinstance(v, (list, tuple)) and len(v) == 2
            },
            "owned_tavern_room": self.owned_tavern_room,
            "rented_tavern_room": self.rented_tavern_room,
            "rented_tavern_hours_remaining": round(max(0.0, float(self.rented_tavern_hours_remaining)), 4),
            "inn_stash": self.inn_stash.to_dict(),
            "no_vacancy_hours_remaining": round(max(0.0, float(self.no_vacancy_hours_remaining)), 4),
            "emergence": self.emergence.to_dict(),
            "quest_log": self.quest_log.to_dict(),
            "far_shore": self.far_shore.to_dict(),
            "world_history": dict(self.world_history),
            "npc_purses": {str(k): max(0, int(v)) for k, v in self.npc_purses.items()},
            "economy_version": ECONOMY_VERSION,
            "mercenary_data": self.mercenary_data,
            "merc_errand": self.merc_errand,
            "garden": self.garden.to_dict(),
            "pond": self.pond.to_dict(),
            "merc_wage_hours_left": self.merc_wage_hours_left,
            "merc_roster": self.merc_roster,
            "active_pet": str(self.active_pet or ""),
            "spellbook": self.spellbook.to_dict(),
            "action_bar": self.action_bar.to_dict(),
            "card_collection": self.card_collection.to_dict(),
            "pets_discovered": sorted(self.pets_discovered),
            "level": max(MIN_LEVEL, min(MAX_LEVEL, int(self.level))),
            "xp": max(0, int(self.xp)),
            "unspent_stat_points": max(0, int(self.unspent_stat_points)),
            "allocated_stats": {k: max(0, int(self.allocated_stats.get(k, 0))) for k in STAT_KEYS},
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> PlayerProfile:
        """Rebuild a profile from saved JSON, filling defaults and migrating saves written by older versions."""
        prof = cls()
        prof.discovered_landmarks = set(str(x) for x in data.get("discovered_landmarks", []))
        for k, v in data.get("professions", {}).items():
            if isinstance(v, dict):
                prof.professions[k] = ProfessionProgress.from_dict(v, k)
        for k, v in data.get("catalog", {}).items():
            if isinstance(v, dict):
                rec = SpecimenRecord.from_dict(v)
                if rec.species_id:
                    prof.catalog[rec.species_id] = rec
        for c in data.get("player_camps", []):
            if isinstance(c, dict) and "x" in c and "z" in c:
                uh = max(0.0, float(c.get("unattended_hours", 0.0)))
                if uh >= CAMP_EXPIRE_GAME_HOURS:
                    continue
                prof.player_camps.append(
                    {
                        "x": float(c["x"]),
                        "z": float(c["z"]),
                        "yaw_deg": float(c.get("yaw_deg", 0.0)),
                        "unattended_hours": uh,
                    }
                )
        raw_inv = data.get("inventory")
        if isinstance(raw_inv, dict):
            prof.inventory = Inventory.from_dict(raw_inv)
        else:
            prof.inventory = default_starter_inventory()
        prof.currency = Currency.from_dict(data.get("currency"))
        prof.show_enemy_health_bars = bool(data.get("show_enemy_health_bars", False))
        prof.sun_shadows = bool(data.get("sun_shadows", True))
        raw_hud = data.get("hud_positions", {})
        if isinstance(raw_hud, dict):
            for hk, hv in raw_hud.items():
                if isinstance(hv, (list, tuple)) and len(hv) == 2:
                    try:
                        hx, hy = float(hv[0]), float(hv[1])
                        if -2.0 <= hx <= 2.0 and -1.0 <= hy <= 1.0:
                            prof.hud_positions[str(hk)] = (round(hx, 4), round(hy, 4))
                    except (TypeError, ValueError):
                        pass
        raw_room = data.get("owned_tavern_room")
        prof.owned_tavern_room = int(raw_room) if isinstance(raw_room, (int, float)) and not isinstance(raw_room, bool) else None
        raw_rented = data.get("rented_tavern_room")
        prof.rented_tavern_room = int(raw_rented) if isinstance(raw_rented, (int, float)) and not isinstance(raw_rented, bool) else None
        prof.rented_tavern_hours_remaining = max(0.0, float(data.get("rented_tavern_hours_remaining", 0.0)))
        if prof.owned_tavern_room is not None or prof.rented_tavern_hours_remaining <= 0.0:
            prof.rented_tavern_room = None
            prof.rented_tavern_hours_remaining = 0.0
        raw_stash = data.get("inn_stash")
        prof.inn_stash = Inventory.from_dict(raw_stash, ensure_starters=False) if isinstance(raw_stash, dict) else Inventory()
        prof.no_vacancy_hours_remaining = max(0.0, float(data.get("no_vacancy_hours_remaining", 0.0)))
        prof.quest_log.load_dict(data.get("quest_log"))
        prof.emergence.load_dict(data.get("emergence"))
        raw_history = data.get("world_history")
        prof.world_history = dict(raw_history) if isinstance(raw_history, dict) else {}
        prof.emergence.ensure_notices(prof.quest_log)
        raw_purses = data.get("npc_purses", {})
        if isinstance(raw_purses, dict):
            for nk, nv in raw_purses.items():
                if isinstance(nv, (int, float)) and not isinstance(nv, bool):
                    prof.npc_purses[str(nk)] = max(0, int(nv))
        if int(data.get("economy_version", 1) or 1) < ECONOMY_VERSION:
            # Pre-overhaul save: reprice carried/stashed gear and scale remembered merchant purses once.
            from assets.items import get_item

            migrate_legacy_inventory(prof.inventory, get_item)
            migrate_legacy_inventory(prof.inn_stash, get_item)
            prof.npc_purses = {k: v * NPC_PURSE_SCALE for k, v in prof.npc_purses.items()}
        # Saves from before the expansion are handed Orlan's chart, now or once the pack has room.
        prof.far_shore = FarShoreState.from_save(data.get("far_shore"))
        deliver_chart(prof.far_shore, prof.inventory)
        prof.spellbook.load_dict(data.get("spellbook"))
        prof.action_bar.load_dict(data.get("action_bar"))
        prof.card_collection = CardCollection.from_dict(data.get("card_collection"))
        raw_merc = data.get("mercenary_data")
        prof.mercenary_data = dict(raw_merc) if isinstance(raw_merc, dict) else None
        from core.merc_roster import sanitize as _sanitize_roster

        prof.merc_roster = _sanitize_roster(data.get("merc_roster"))
        if isinstance(prof.mercenary_data, dict):
            # Pre-roster saves: seed the roster from the one living merc so its level carries over.
            sid = str(prof.mercenary_data.get("species_id", "") or "")
            if sid and sid not in prof.merc_roster:
                prof.merc_roster[sid] = {**prof.mercenary_data, "fallen": False}
        from assets.items.pet_catalog import PET_SPEC_BY_ID

        raw_pets = data.get("pets_discovered", [])
        prof.pets_discovered = {str(p) for p in raw_pets if str(p) in PET_SPEC_BY_ID} if isinstance(raw_pets, list) else set()
        raw_active = str(data.get("active_pet", "") or "")
        prof.active_pet = raw_active if raw_active in PET_SPEC_BY_ID else ""
        if prof.active_pet:
            prof.pets_discovered.add(prof.active_pet)
        raw_left = data.get("merc_wage_hours_left")
        prof.merc_wage_hours_left = (
            max(0.0, float(raw_left)) if isinstance(raw_left, (int, float)) and not isinstance(raw_left, bool) else None
        )
        prof.garden.load_dict(data.get("garden"))
        prof.pond.load_dict(data.get("pond"))
        raw_errand = data.get("merc_errand")
        prof.merc_errand = dict(raw_errand) if isinstance(raw_errand, dict) and prof.mercenary_data else None
        if "level" not in data:
            # Existing pre-leveling save file: start at level 10 with accumulated stat points.
            prof.level = LEGACY_SAVE_START_LEVEL
            prof.xp = 0
            prof.unspent_stat_points = max(0, LEGACY_SAVE_START_LEVEL - MIN_LEVEL)
            prof.allocated_stats = {k: 0 for k in STAT_KEYS}
        else:
            raw_lvl = data.get("level", MIN_LEVEL)
            prof.level = (
                max(MIN_LEVEL, min(MAX_LEVEL, int(raw_lvl)))
                if isinstance(raw_lvl, (int, float)) and not isinstance(raw_lvl, bool)
                else MIN_LEVEL
            )
            raw_xp = data.get("xp", 0)
            prof.xp = (
                0
                if prof.level >= MAX_LEVEL
                else (
                    max(0, int(raw_xp))
                    if isinstance(raw_xp, (int, float)) and not isinstance(raw_xp, bool)
                    else 0
                )
            )
            raw_pts = data.get("unspent_stat_points", 0)
            prof.unspent_stat_points = (
                max(0, int(raw_pts))
                if isinstance(raw_pts, (int, float)) and not isinstance(raw_pts, bool)
                else 0
            )
            raw_alloc = data.get("allocated_stats")
            prof.allocated_stats = {k: 0 for k in STAT_KEYS}
            if isinstance(raw_alloc, dict):
                for sk in STAT_KEYS:
                    sv = raw_alloc.get(sk, 0)
                    if isinstance(sv, (int, float)) and not isinstance(sv, bool):
                        prof.allocated_stats[sk] = max(0, int(sv))
        prof.bind_requirements()
        return prof


@dataclass(frozen=True)
class ProfessionSpec:
    """Declarative metadata for each discovery/crafting profession in the Catch Book & HUD."""

    id: str
    label: str
    short_tab: str
    hotkey_num: int
    tab_x: float
    metric_unit: str
    shiny_label: str
    is_gathering: bool
    stage_scale: float
    stage_offset: tuple[float, float, float]


PROFESSION_SPECS: tuple[ProfessionSpec, ...] = (
    ProfessionSpec("fishing", "FISHING", "Fish", 1, -0.811, "cm", "SHINY", True, 1.05, (0.0, 0.08, -0.24)),
    ProfessionSpec("mining", "MINING", "Mine", 2, -0.693, "ct", "SHINY", True, 0.66, (0.0, -0.08, -0.44)),
    ProfessionSpec("herbalism", "HERBALISM", "Herb", 3, -0.575, "g", "SHINY", True, 1.18, (0.0, -0.34, -0.44)),
    ProfessionSpec("cooking", "COOKING", "Cook", 4, -0.457, "HP", "MASTERWORK", False, 1.24, (0.0, -0.215, 0.14)),
    ProfessionSpec("alchemy", "ALCHEMY", "Brew", 5, -0.339, "s", "QUINTESSENCE", False, 0.80, (0.0, -0.47, -0.44)),
)

PROFESSION_REGISTRY: dict[str, ProfessionSpec] = {sp.id: sp for sp in PROFESSION_SPECS}
PROFESSION_IDS: tuple[str, ...] = tuple(sp.id for sp in PROFESSION_SPECS)
