"""Modular profession & discovery catalog framework for mesa-adventure.

Designed so Fishing is the first plug-in profession and future discovery professions
(Foraging, Rockhounding, Birdwatching, etc.) reuse the exact same XP curve, catalog
records, rarity tiers, and JSON persistence layer.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


RARITY_ORDER = ("common", "uncommon", "rare", "mythic")

RARITY_LABELS = {
    "common": "COMMON",
    "uncommon": "UNCOMMON",
    "rare": "RARE",
    "mythic": "MYTHIC",
}

RARITY_RGB: dict[str, tuple[int, int, int]] = {
    "common": (196, 206, 220),
    "uncommon": (98, 224, 146),
    "rare": (108, 184, 255),
    "mythic": (236, 134, 255),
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
    """Persistent discovery record for one catalogable specimen (fish, mineral, flora, etc.)."""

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
    """Top-level persistent player progression across landmarks and all professions."""

    discovered_landmarks: set[str] = field(default_factory=set)
    professions: dict[str, ProfessionProgress] = field(default_factory=dict)
    catalog: dict[str, SpecimenRecord] = field(default_factory=dict)

    def get_profession(self, key: str) -> ProfessionProgress:
        if key not in self.professions:
            self.professions[key] = ProfessionProgress(name=key)
        return self.professions[key]

    def get_record(self, species_id: str) -> SpecimenRecord:
        if species_id not in self.catalog:
            self.catalog[species_id] = SpecimenRecord(species_id=species_id)
        return self.catalog[species_id]

    def to_dict(self) -> dict[str, Any]:
        return {
            "version": 1,
            "discovered_landmarks": sorted(self.discovered_landmarks),
            "professions": {k: v.to_dict() for k, v in self.professions.items()},
            "catalog": {k: v.to_dict() for k, v in self.catalog.items() if v.discovered},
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
        return prof
