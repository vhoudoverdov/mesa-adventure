"""Modular, engine-agnostic profession & Catch Book framework for mesa-adventure.

Future discovery professions (Foraging, Rockhounding, Birdwatching, etc.) plug into
this same XP curve, SpecimenRecord schema, and JSON PlayerProfile persistence layer.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from core.currency import Currency
from core.emergence import EmergenceManager
from core.inventory import Inventory, default_starter_inventory

CAMP_EXPIRE_GAME_HOURS: float = 6.0
CAMP_ATTEND_RADIUS: float = 18.0


RARITY_ORDER = ("common", "uncommon", "rare", "mythic")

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
    hud_positions: dict[str, tuple[float, float]] = field(default_factory=dict)
    owned_tavern_room: int | None = None
    inn_stash: Inventory = field(default_factory=Inventory)
    no_vacancy_hours_remaining: float = 0.0
    emergence: EmergenceManager = field(default_factory=EmergenceManager)
    npc_purses: dict[str, int] = field(default_factory=dict)
    mercenary_data: dict[str, Any] | None = None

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
            "hud_positions": {
                str(k): [round(float(v[0]), 4), round(float(v[1]), 4)]
                for k, v in self.hud_positions.items()
                if isinstance(v, (list, tuple)) and len(v) == 2
            },
            "owned_tavern_room": self.owned_tavern_room,
            "inn_stash": self.inn_stash.to_dict(),
            "no_vacancy_hours_remaining": round(max(0.0, float(self.no_vacancy_hours_remaining)), 4),
            "emergence": self.emergence.to_dict(),
            "npc_purses": {str(k): max(0, int(v)) for k, v in self.npc_purses.items()},
            "mercenary_data": self.mercenary_data,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> PlayerProfile:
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
        raw_stash = data.get("inn_stash")
        prof.inn_stash = Inventory.from_dict(raw_stash, ensure_starters=False) if isinstance(raw_stash, dict) else Inventory()
        prof.no_vacancy_hours_remaining = max(0.0, float(data.get("no_vacancy_hours_remaining", 0.0)))
        prof.emergence.load_dict(data.get("emergence"))
        raw_purses = data.get("npc_purses", {})
        if isinstance(raw_purses, dict):
            for nk, nv in raw_purses.items():
                if isinstance(nv, (int, float)) and not isinstance(nv, bool):
                    prof.npc_purses[str(nk)] = max(0, int(nv))
        raw_merc = data.get("mercenary_data")
        prof.mercenary_data = dict(raw_merc) if isinstance(raw_merc, dict) else None
        return prof
