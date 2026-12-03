"""Engine-agnostic Fishing Profession logic for mesa-adventure.

Includes 12 zone-specific blocky fish species across Red-Rock Mesa, Emerald Valley,
and Alpine Peaks, skill-scaled chill bite/catch mechanics, and shoreline cast scanning.
"""
from __future__ import annotations

import math
import random
from dataclasses import dataclass

from assets.professions.core import RARITY_XP, PlayerProfile
from world.overworld_data import WorldData, dominant_biome, sample_terrain_height, sample_water_level


@dataclass(frozen=True)
class FishSpecies:
    id: str
    name: str
    biome: str                           # "mesa" | "valley" | "alpine"
    rarity: str                          # "common" | "uncommon" | "rare" | "mythic"
    min_cm: float
    max_cm: float
    body_shape: str                      # "plump" | "sleek" | "whisker" | "titan"
    body_rgb: tuple[int, int, int]
    belly_rgb: tuple[int, int, int]
    fin_rgb: tuple[int, int, int]
    shiny_body_rgb: tuple[int, int, int]
    shiny_fin_rgb: tuple[int, int, int]
    preferred_phases: tuple[str, ...]
    lore: str


FISH_CATALOG: tuple[FishSpecies, ...] = (
    # --- Red-Rock Mesa Canyon ---
    FishSpecies(
        id="mesa_sunfish",
        name="Canyon Sunfish",
        biome="mesa",
        rarity="common",
        min_cm=14.0,
        max_cm=28.0,
        body_shape="plump",
        body_rgb=(242, 152, 54),
        belly_rgb=(252, 218, 126),
        fin_rgb=(224, 96, 52),
        shiny_body_rgb=(255, 224, 78),
        shiny_fin_rgb=(92, 244, 255),
        preferred_phases=(),
        lore="Basks in warm turquoise shallows beside red-rock ledges.",
    ),
    FishSpecies(
        id="copper_catfish",
        name="Copperhead Catfish",
        biome="mesa",
        rarity="uncommon",
        min_cm=28.0,
        max_cm=58.0,
        body_shape="whisker",
        body_rgb=(176, 98, 62),
        belly_rgb=(218, 174, 136),
        fin_rgb=(132, 68, 46),
        shiny_body_rgb=(248, 178, 86),
        shiny_fin_rgb=(255, 114, 184),
        preferred_phases=("SUNSET", "NIGHT"),
        lore="Cruises the shady canyon floor beneath wooden crossings.",
    ),
    FishSpecies(
        id="sunburst_gar",
        name="Sunburst Gar",
        biome="mesa",
        rarity="rare",
        min_cm=46.0,
        max_cm=88.0,
        body_shape="sleek",
        body_rgb=(226, 94, 64),
        belly_rgb=(248, 198, 122),
        fin_rgb=(252, 188, 64),
        shiny_body_rgb=(255, 108, 196),
        shiny_fin_rgb=(255, 238, 104),
        preferred_phases=("DAWN", "SUNSET"),
        lore="Darts like a fiery arrow through sunset reflections under the Sandstone Arch.",
    ),
    FishSpecies(
        id="mirage_koi",
        name="Mirage Koi",
        biome="mesa",
        rarity="mythic",
        min_cm=42.0,
        max_cm=80.0,
        body_shape="plump",
        body_rgb=(250, 236, 222),
        belly_rgb=(246, 112, 86),
        fin_rgb=(66, 228, 242),
        shiny_body_rgb=(112, 246, 255),
        shiny_fin_rgb=(255, 204, 72),
        preferred_phases=("SUNSET", "NIGHT"),
        lore="A desert legend whose scales shimmer like liquid canyon sunset.",
    ),
    # --- Emerald Pine Valley ---
    FishSpecies(
        id="brook_trout",
        name="Brook Trout",
        biome="valley",
        rarity="common",
        min_cm=16.0,
        max_cm=34.0,
        body_shape="sleek",
        body_rgb=(74, 152, 106),
        belly_rgb=(236, 176, 134),
        fin_rgb=(218, 106, 76),
        shiny_body_rgb=(88, 236, 178),
        shiny_fin_rgb=(255, 212, 84),
        preferred_phases=(),
        lore="Loves crisp, brisk currents curling past emerald pine groves.",
    ),
    FishSpecies(
        id="emerald_bass",
        name="Emerald Bass",
        biome="valley",
        rarity="uncommon",
        min_cm=26.0,
        max_cm=54.0,
        body_shape="plump",
        body_rgb=(54, 168, 96),
        belly_rgb=(188, 228, 184),
        fin_rgb=(36, 118, 72),
        shiny_body_rgb=(98, 250, 146),
        shiny_fin_rgb=(124, 216, 255),
        preferred_phases=("DAY", "SUNSET"),
        lore="Lurks calmly beneath valley footbridges waiting for drifting insects.",
    ),
    FishSpecies(
        id="silver_salmon",
        name="Silver Salmon",
        biome="valley",
        rarity="rare",
        min_cm=48.0,
        max_cm=90.0,
        body_shape="sleek",
        body_rgb=(136, 178, 216),
        belly_rgb=(236, 152, 156),
        fin_rgb=(88, 128, 172),
        shiny_body_rgb=(212, 238, 255),
        shiny_fin_rgb=(255, 126, 206),
        preferred_phases=("DAWN", "DAY"),
        lore="Powerfully leaps upstream past Pinewood Cabin in the morning light.",
    ),
    FishSpecies(
        id="moonlight_carp",
        name="Moonlight Carp",
        biome="valley",
        rarity="mythic",
        min_cm=44.0,
        max_cm=84.0,
        body_shape="plump",
        body_rgb=(98, 108, 232),
        belly_rgb=(176, 188, 252),
        fin_rgb=(255, 214, 92),
        shiny_body_rgb=(224, 132, 255),
        shiny_fin_rgb=(98, 248, 255),
        preferred_phases=("NIGHT",),
        lore="Rises softly when starlight and warm cabin lanterns kiss the river.",
    ),
    # --- Alpine Snow Peaks ---
    FishSpecies(
        id="glacial_char",
        name="Glacial Char",
        biome="alpine",
        rarity="common",
        min_cm=18.0,
        max_cm=38.0,
        body_shape="sleek",
        body_rgb=(102, 148, 194),
        belly_rgb=(242, 146, 126),
        fin_rgb=(224, 116, 96),
        shiny_body_rgb=(136, 236, 255),
        shiny_fin_rgb=(255, 198, 92),
        preferred_phases=(),
        lore="Thrives in crystal snowmelt just off the frozen lake dock.",
    ),
    FishSpecies(
        id="frost_pike",
        name="Frost Pike",
        biome="alpine",
        rarity="uncommon",
        min_cm=38.0,
        max_cm=76.0,
        body_shape="sleek",
        body_rgb=(76, 182, 196),
        belly_rgb=(214, 238, 248),
        fin_rgb=(54, 134, 154),
        shiny_body_rgb=(142, 252, 236),
        shiny_fin_rgb=(188, 142, 255),
        preferred_phases=("DAY", "SUNSET"),
        lore="Patrols the pale-cyan edges of the frozen alpine basin.",
    ),
    FishSpecies(
        id="crystal_loach",
        name="Crystal Loach",
        biome="alpine",
        rarity="rare",
        min_cm=24.0,
        max_cm=50.0,
        body_shape="whisker",
        body_rgb=(134, 236, 252),
        belly_rgb=(228, 248, 255),
        fin_rgb=(92, 188, 255),
        shiny_body_rgb=(255, 242, 152),
        shiny_fin_rgb=(236, 118, 255),
        preferred_phases=("SUNSET", "NIGHT"),
        lore="Drawn toward the luminous cyan hum of the Frostglow Shrine.",
    ),
    FishSpecies(
        id="aurora_sturgeon",
        name="Aurora Sturgeon",
        biome="alpine",
        rarity="mythic",
        min_cm=72.0,
        max_cm=138.0,
        body_shape="titan",
        body_rgb=(74, 132, 228),
        belly_rgb=(162, 228, 252),
        fin_rgb=(214, 112, 252),
        shiny_body_rgb=(112, 252, 212),
        shiny_fin_rgb=(255, 216, 88),
        preferred_phases=("NIGHT", "DAWN"),
        lore="An ancient alpine giant whose armored plates glow like northern lights.",
    ),
)

FISH_BY_ID: dict[str, FishSpecies] = {f.id: f for f in FISH_CATALOG}


@dataclass
class CatchResult:
    species: FishSpecies
    size_cm: float
    is_shiny: bool
    xp_gained: int
    leveled_up: bool
    new_level: int
    is_new_species: bool
    is_new_record: bool


def fishing_stats_for_level(level: int) -> dict[str, float]:
    """Return skill-derived gameplay modifiers for a given Fishing level."""
    lv = max(1, level)
    return {
        "wait_mult": max(0.48, 1.0 - (lv - 1) * 0.055),
        "window_bonus_s": min(0.75, (lv - 1) * 0.075),
        "shiny_chance": min(0.25, 0.06 + (lv - 1) * 0.015),
        "size_bias": min(0.32, (lv - 1) * 0.03),
    }


def roll_fish_catch(
    biome: str,
    phase_name: str,
    level: int,
    rng: random.Random | None = None,
) -> tuple[FishSpecies, float, bool]:
    """Roll a zone-appropriate fish species, specimen size (cm), and shiny status."""
    r = rng or random
    biome_map = {
        "taiga": "alpine",
        "prairie": "valley",
        "fen": "valley",
        "hollow": "valley",
        "badlands": "mesa",
        "caldera": "mesa",
        "dwarven": "mesa",
    }
    lookup_biome = biome_map.get(biome, biome)
    pool = [f for f in FISH_CATALOG if f.biome == lookup_biome]
    if not pool:
        pool = list(FISH_CATALOG)

    lv = max(1, level)
    base_weights = {
        "common": 54.0,
        "uncommon": 28.0 + (lv - 1) * 1.4,
        "rare": 13.0 + (lv - 1) * 1.6,
        "mythic": 4.0 + (lv - 1) * 1.0,
    }
    weights: list[float] = []
    for sp in pool:
        w = base_weights[sp.rarity]
        if sp.preferred_phases and phase_name in sp.preferred_phases:
            w *= 1.55
        weights.append(w)

    species = r.choices(pool, weights=weights, k=1)[0]
    stats = fishing_stats_for_level(lv)
    is_shiny = r.random() < stats["shiny_chance"]

    t_roll = min(1.0, max(0.0, r.triangular(0.0, 1.0, 0.36 + stats["size_bias"] + (0.14 if is_shiny else 0.0))))
    size_cm = round(species.min_cm + (species.max_cm - species.min_cm) * t_roll, 1)
    return species, size_cm, is_shiny


def find_cast_target(px: float, pz: float, facing_deg: float, world: WorldData) -> tuple[float, float, float] | None:
    """Scan ahead of the explorer (Ursina Y rotation: 0 deg = +Z) for water to cast into."""
    base_rad = math.radians(facing_deg)
    for ang_off in (0.0, 0.28, -0.28, 0.58, -0.58, 0.95, -0.95):
        ang = base_rad + ang_off
        dx = math.sin(ang)
        dz = math.cos(ang)
        for dist in (2.4, 3.2, 4.0, 4.8, 5.6, 1.6, 6.4):
            tx = px + dx * dist
            tz = pz + dz * dist
            ty = float(sample_terrain_height(tx, tz))
            wy = float(sample_water_level(tx, tz))
            if ty < wy - 0.04:
                return tx, wy, tz
    return None


class FishingSession:
    """Chill state machine for casting, waiting for a bite, catching, and celebrating."""

    IDLE = "idle"
    WAITING = "waiting"
    BITE = "bite"
    CAUGHT = "caught"

    def __init__(self) -> None:
        self.state: str = self.IDLE
        self.bobber_x: float = 0.0
        self.bobber_y: float = 0.0
        self.bobber_z: float = 0.0
        self.cast_deg: float = 0.0
        self.biome: str = "mesa"

        self.timer: float = 0.0
        self.wait_duration: float = 0.0
        self.bite_window: float = 1.6

        self.pending_species: FishSpecies | None = None
        self.pending_size: float = 0.0
        self.pending_shiny: bool = False
        self.last_result: CatchResult | None = None

    @property
    def is_active(self) -> bool:
        return self.state != self.IDLE

    def cancel(self) -> None:
        self.state = self.IDLE
        self.pending_species = None

    def try_cast(
        self,
        px: float,
        pz: float,
        facing_deg: float,
        world: WorldData,
        phase_name: str,
        profile: PlayerProfile,
        rng: random.Random | None = None,
    ) -> tuple[bool, str]:
        target = find_cast_target(px, pz, facing_deg, world)
        if target is None:
            return False, "Walk closer to a river, bridge, or dock to cast [F]"

        r = rng or random
        bx, by, bz = target
        self.bobber_x, self.bobber_y, self.bobber_z = bx, by, bz
        self.cast_deg = math.degrees(math.atan2(bx - px, bz - pz))
        self.biome = dominant_biome(bx, bz)

        prof = profile.get_profession("fishing")
        stats = fishing_stats_for_level(prof.level)
        sp, sz, shiny = roll_fish_catch(self.biome, phase_name, prof.level, rng=r)

        self.pending_species = sp
        self.pending_size = sz
        self.pending_shiny = shiny

        self.wait_duration = r.uniform(2.0, 4.4) * stats["wait_mult"]
        base_win = {"common": 1.65, "uncommon": 1.45, "rare": 1.25, "mythic": 1.10}[sp.rarity]
        self.bite_window = base_win + stats["window_bonus_s"]
        self.timer = 0.0
        self.state = self.WAITING
        return True, f"Line cast into {self.biome.title()} waters... watch the bobber!"

    def attempt_reel(self, profile: PlayerProfile) -> tuple[str, CatchResult | None]:
        if self.state == self.WAITING:
            self.cancel()
            return "Reeled in early—no bite yet.", None

        if self.state == self.BITE and self.pending_species is not None:
            sp = self.pending_species
            sz = self.pending_size
            shiny = self.pending_shiny

            prof = profile.get_profession("fishing")
            prof.total_catches += 1
            if shiny:
                prof.shiny_catches += 1
            xp = RARITY_XP[sp.rarity] * (2 if shiny else 1)
            leveled = prof.add_xp(xp)

            rec = profile.get_record(sp.id)
            is_new, is_pb = rec.record_catch(sz, shiny, self.biome)

            res = CatchResult(
                species=sp,
                size_cm=sz,
                is_shiny=shiny,
                xp_gained=xp,
                leveled_up=leveled,
                new_level=prof.level,
                is_new_species=is_new,
                is_new_record=is_pb,
            )
            self.last_result = res
            self.state = self.CAUGHT
            self.timer = 0.0

            tags: list[str] = []
            if shiny:
                tags.append("*SHINY*")
            if is_new:
                tags.append("NEW!")
            elif is_pb:
                tags.append("PB!")
            if leveled:
                tags.append(f"FISHING LV.{prof.level}!")
            tag_s = f" [{' | '.join(tags)}]" if tags else ""
            msg = f"Caught {sp.name} ({sz:.1f} cm) +{xp} XP{tag_s}"
            return msg, res

        return "", None

    def update(self, dt: float) -> str | None:
        if self.state == self.IDLE:
            return None
        self.timer += dt

        if self.state == self.WAITING:
            if self.timer >= self.wait_duration:
                self.state = self.BITE
                self.timer = 0.0
                return "! BITE ! Press [Space] or [F] to reel in!"
        elif self.state == self.BITE:
            if self.timer >= self.bite_window:
                self.cancel()
                return "The fish slipped off the hook... press [F] to cast again."
        elif self.state == self.CAUGHT:
            if self.timer >= 2.2:
                self.cancel()
        return None
