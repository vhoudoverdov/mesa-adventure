"""Modular Fishing Profession for mesa-adventure.

Provides:
- 12 zone-specific blocky fish species across Red-Rock Mesa, Emerald Valley, and Alpine Peaks
- Skill-scaled chill bite/catch mechanics (bite speed, reaction window, rarity weights, shiny odds)
- Reusable 3D blocky fish geometry builder (used both for in-world catches and 3D virtual taxidermy)
- In-world 3D rod, arching line, bobbing red/white bobber, splash particles, and catch leap animation
"""
from __future__ import annotations

import math
import random
from dataclasses import dataclass

import numpy as np

from professions import RARITY_XP, PlayerProfile
from world import MeshBuilder, World, dominant_biome, sample_terrain_height, sample_water_level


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
    preferred_phases: tuple[str, ...]    # empty = any time, else ("SUNSET", "NIGHT", ...)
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
    pool = [f for f in FISH_CATALOG if f.biome == biome]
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

    # Triangular size distribution nudged slightly larger by skill & shiny luck
    t_roll = min(1.0, max(0.0, r.triangular(0.0, 1.0, 0.36 + stats["size_bias"] + (0.14 if is_shiny else 0.0))))
    size_cm = round(species.min_cm + (species.max_cm - species.min_cm) * t_roll, 1)
    return species, size_cm, is_shiny


def build_fish_mesh(
    mb: MeshBuilder,
    species: FishSpecies,
    cx: float,
    cy: float,
    cz: float,
    scale: float = 1.0,
    yaw: float = 0.0,
    pitch: float = 0.0,
    is_shiny: bool = False,
    time_s: float = 0.0,
    silhouette: bool = False,
) -> None:
    """Build a distinctive blocky 3D fish model oriented along local +X (head at +X, tail at -X)."""
    cy_y, sy_y = math.cos(yaw), math.sin(yaw)
    cp_p, sp_p = math.cos(pitch), math.sin(pitch)

    def xform(lx: float, ly: float, lz: float) -> tuple[float, float, float]:
        # Apply pitch around Z (lifting head +X up/down), then yaw around Y
        rx = lx * cp_p - ly * sp_p
        ry = lx * sp_p + ly * cp_p
        rz = lz
        wx = cx + (rx * cy_y + rz * sy_y) * scale
        wy = cy + ry * scale
        wz = cz + (-rx * sy_y + rz * cy_y) * scale
        return wx, wy, wz

    if silhouette:
        body_c = (28, 34, 48)
        belly_c = (22, 26, 38)
        fin_c = (34, 42, 58)
        eye_c = (52, 62, 82)
        em = 0.0
    elif is_shiny:
        # Subtle animated iridescent shimmer for Shiny catches!
        pulse = 0.5 + 0.5 * math.sin(time_s * 4.5)
        b0 = species.shiny_body_rgb
        f0 = species.shiny_fin_rgb
        body_c = (
            min(255, int(b0[0] * (0.88 + 0.16 * pulse) + f0[0] * 0.10)),
            min(255, int(b0[1] * (0.88 + 0.16 * pulse) + f0[1] * 0.10)),
            min(255, int(b0[2] * (0.88 + 0.16 * pulse) + f0[2] * 0.10)),
        )
        belly_c = (248, 246, 224)
        fin_c = f0
        eye_c = (255, 250, 180)
        em = 0.42
    else:
        body_c = species.body_rgb
        belly_c = species.belly_rgb
        fin_c = species.fin_rgb
        eye_c = (18, 22, 32)
        em = 0.25 if species.rarity == "mythic" else 0.0

    # Proportions by silhouette archetype
    if species.body_shape == "plump":
        bl, bh, bw = 1.05, 0.58, 0.34
    elif species.body_shape == "sleek":
        bl, bh, bw = 1.45, 0.36, 0.26
    elif species.body_shape == "whisker":
        bl, bh, bw = 1.25, 0.40, 0.38
    else:  # "titan" sturgeon
        bl, bh, bw = 1.72, 0.46, 0.36

    wiggle = math.sin(time_s * 8.5) * 0.07

    # Upper body + lower belly stripe
    mb.add_box(*xform(0.0, bh * 0.14, 0.0), bl * scale, bh * 0.62 * scale, bw * scale, body_c, yaw=yaw, emissive=em)
    mb.add_box(*xform(0.02, -bh * 0.24, 0.0), bl * 0.88 * scale, bh * 0.34 * scale, bw * 0.90 * scale, belly_c, yaw=yaw, emissive=em * 0.6)

    # Tapered snout / head
    mb.add_box(*xform(bl * 0.52, -0.02, 0.0), bl * 0.28 * scale, bh * 0.58 * scale, bw * 0.78 * scale, body_c, yaw=yaw, emissive=em)

    # Eyes on both sides of head
    mb.add_box(*xform(bl * 0.46, bh * 0.14, bw * 0.42), 0.11 * scale, 0.11 * scale, 0.06 * scale, eye_c, yaw=yaw, emissive=0.4 if is_shiny else 0.0)
    mb.add_box(*xform(bl * 0.46, bh * 0.14, -bw * 0.42), 0.11 * scale, 0.11 * scale, 0.06 * scale, eye_c, yaw=yaw, emissive=0.4 if is_shiny else 0.0)

    # Dorsal fin
    mb.add_box(*xform(-0.04, bh * 0.54, 0.0), bl * 0.46 * scale, bh * 0.34 * scale, 0.08 * scale, fin_c, yaw=yaw, emissive=em * 1.1)

    # Pectoral side fins
    mb.add_box(*xform(0.16, -bh * 0.18, bw * 0.56), 0.26 * scale, 0.12 * scale, 0.16 * scale, fin_c, yaw=yaw, emissive=em)
    mb.add_box(*xform(0.16, -bh * 0.18, -bw * 0.56), 0.26 * scale, 0.12 * scale, 0.16 * scale, fin_c, yaw=yaw, emissive=em)

    # Forked wiggling tail
    mb.add_box(*xform(-bl * 0.56, 0.0, wiggle * 0.5), 0.24 * scale, bh * 0.42 * scale, bw * 0.45 * scale, body_c, yaw=yaw, emissive=em)
    mb.add_box(*xform(-bl * 0.74, bh * 0.20, wiggle), 0.26 * scale, bh * 0.32 * scale, 0.09 * scale, fin_c, yaw=yaw, emissive=em * 1.1)
    mb.add_box(*xform(-bl * 0.74, -bh * 0.20, wiggle), 0.26 * scale, bh * 0.32 * scale, 0.09 * scale, fin_c, yaw=yaw, emissive=em * 1.1)

    # Archetype accents (catfish/loach whiskers or titan dorsal plates)
    if species.body_shape == "whisker":
        mb.add_box(*xform(bl * 0.64, -bh * 0.16, bw * 0.32), 0.28 * scale, 0.05 * scale, 0.05 * scale, fin_c, yaw=yaw, emissive=em)
        mb.add_box(*xform(bl * 0.64, -bh * 0.16, -bw * 0.32), 0.28 * scale, 0.05 * scale, 0.05 * scale, fin_c, yaw=yaw, emissive=em)
    elif species.body_shape == "titan":
        for k in (-0.36, -0.10, 0.16, 0.38):
            mb.add_box(*xform(k, bh * 0.46, 0.0), 0.14 * scale, 0.14 * scale, 0.12 * scale, fin_c, yaw=yaw, emissive=0.75 if not silhouette else 0.0)


def find_cast_target(px: float, pz: float, facing_yaw: float, world: World) -> tuple[float, float, float] | None:
    """Scan ahead of the explorer for water to cast a bobber into. Returns (wx, wy, wz) or None."""
    # Check dead-ahead first, then gentle side fans so casting from angled banks/bridges feels effortless
    for ang_off in (0.0, 0.28, -0.28, 0.56, -0.56, 0.90, -0.90):
        ang = facing_yaw + ang_off
        dx = math.sin(ang)
        dz = math.cos(ang)
        for dist in (2.2, 3.0, 3.8, 4.6, 5.4, 1.5, 6.2):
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
        self.cast_yaw: float = 0.0
        self.biome: str = "mesa"

        self.timer: float = 0.0
        self.wait_duration: float = 0.0
        self.bite_window: float = 1.4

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
        facing_yaw: float,
        world: World,
        phase_name: str,
        profile: PlayerProfile,
        rng: random.Random | None = None,
    ) -> tuple[bool, str]:
        """Attempt to cast into nearby water. Returns (ok, status_message)."""
        target = find_cast_target(px, pz, facing_yaw, world)
        if target is None:
            return False, "Walk closer to a river, bridge, or dock to cast [F]"

        r = rng or random
        bx, by, bz = target
        self.bobber_x, self.bobber_y, self.bobber_z = bx, by, bz
        self.cast_yaw = math.atan2(bx - px, bz - pz)
        self.biome = dominant_biome(bx, bz)

        prof = profile.get_profession("fishing")
        stats = fishing_stats_for_level(prof.level)
        sp, sz, shiny = roll_fish_catch(self.biome, phase_name, prof.level, rng=r)

        self.pending_species = sp
        self.pending_size = sz
        self.pending_shiny = shiny

        # Chill wait duration & generous skill-scaled reaction window
        self.wait_duration = r.uniform(2.0, 4.4) * stats["wait_mult"]
        base_win = {"common": 1.65, "uncommon": 1.45, "rare": 1.25, "mythic": 1.10}[sp.rarity]
        self.bite_window = base_win + stats["window_bonus_s"]
        self.timer = 0.0
        self.state = self.WAITING
        return True, f"Line cast into {self.biome.title()} waters... watch the bobber!"

    def attempt_reel(self, profile: PlayerProfile) -> tuple[str, CatchResult | None]:
        """Handle Space / F while fishing. Returns (message, CatchResult | None)."""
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
            tag_s = f" [{' '.join(tags)}]" if tags else ""
            msg = f"Caught {sp.name} ({sz:.1f} cm) +{xp} XP{tag_s}"
            return msg, res

        return "", None

    def update(self, dt: float) -> str | None:
        """Advance fishing timers. Returns an optional status message on state transitions."""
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
            if self.timer >= 2.1:
                self.cancel()
        return None

    def hud_prompt(self) -> tuple[str, tuple[int, int, int]] | None:
        """Return an optional crisp center-banner prompt + foreground RGB while fishing."""
        if self.state == self.WAITING:
            dots = "." * (1 + int(self.timer * 2.5) % 3)
            return f"FISHING: Watching the bobber{dots:<3}  ([WASD] or [F] cancel)", (176, 224, 248)
        if self.state == self.BITE:
            rem = max(0.0, self.bite_window - self.timer)
            bars = max(1, int(round((rem / max(0.1, self.bite_window)) * 10)))
            meter = "#" * bars + "-" * (10 - bars)
            return f"!! BITE !!  PRESS [SPACE] OR [F] TO REEL!  [{meter}]", (255, 228, 92)
        return None

    def build_3d_mesh(self, px: float, py: float, pz: float, time_s: float) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        """Build 3D rod, arching line, bobbing bobber, splash particles, and leaping caught fish."""
        if self.state == self.IDLE:
            return (
                np.zeros((0, 3, 3), dtype=np.float32),
                np.zeros((0, 3), dtype=np.float32),
                np.zeros((0,), dtype=np.float32),
            )

        mb = MeshBuilder()
        yaw = self.cast_yaw
        s, c = math.sin(yaw), math.cos(yaw)

        # Rod handle near explorer's right hand -> tip extending up & forward
        rx0 = px + 0.34 * c + 0.25 * s
        ry0 = py + 0.88
        rz0 = pz - 0.34 * s + 0.25 * c

        bend = 0.22 if self.state == self.BITE else 0.0
        tip_x = rx0 + 1.15 * s
        tip_y = ry0 + 1.05 - bend
        tip_z = rz0 + 1.15 * c

        # Segmented blocky fishing rod (5 segments so it reads cleanly in 2x2 quadrants)
        for k in range(5):
            t = (k + 0.5) / 5.0
            sx_p = rx0 + (tip_x - rx0) * t
            sy_p = ry0 + (tip_y - ry0) * t + (0.08 * t * (1.0 - t))
            sz_p = rz0 + (tip_z - rz0) * t
            mb.add_box(sx_p, sy_p, sz_p, 0.09, 0.09, 0.30, (148, 98, 56), yaw=yaw)

        if self.state in (self.WAITING, self.BITE):
            # Bobber height on water
            if self.state == self.BITE:
                dip = -0.18 - 0.10 * abs(math.sin(time_s * 18.0))
            else:
                dip = 0.04 * math.sin(time_s * 3.6)

            bx = self.bobber_x
            by = self.bobber_y + 0.08 + dip
            bz = self.bobber_z

            # Arching fishing line dots between rod tip and bobber
            for k in range(1, 7):
                t = k / 7.0
                sag = -0.24 * t * (1.0 - t)
                lx = tip_x + (bx - tip_x) * t
                ly = tip_y + (by - tip_y) * t + sag
                lz = tip_z + (bz - tip_z) * t
                mb.add_box(lx, ly, lz, 0.05, 0.05, 0.05, (232, 240, 248), emissive=0.3)

            # Iconic red-top / white-bottom blocky bobber!
            mb.add_box(bx, by + 0.07, bz, 0.18, 0.12, 0.18, (242, 66, 66), emissive=0.35)
            mb.add_box(bx, by - 0.04, bz, 0.18, 0.10, 0.18, (244, 246, 250), emissive=0.20)

            # Gentle expanding water ripple squares on waiting, dramatic splash + golden "!" on BITE!
            if self.state == self.BITE:
                for i in range(6):
                    ang = i * (math.pi / 3.0) + time_s * 5.0
                    rad = 0.32 + 0.25 * ((time_s * 3.5 + i * 0.2) % 1.0)
                    sh = 0.18 + 0.35 * math.sin(((time_s * 6.0 + i) % 1.0) * math.pi)
                    mb.add_box(
                        bx + math.cos(ang) * rad,
                        self.bobber_y + sh,
                        bz + math.sin(ang) * rad,
                        0.12,
                        0.12,
                        0.12,
                        (182, 242, 255),
                        emissive=0.75,
                    )
                # Floating golden exclamation beacon right above the bobber!
                mb.add_box(bx, self.bobber_y + 0.95, bz, 0.14, 0.42, 0.14, (255, 224, 68), emissive=1.0)
                mb.add_box(bx, self.bobber_y + 0.56, bz, 0.14, 0.14, 0.14, (255, 224, 68), emissive=1.0)
            else:
                ring_r = 0.28 + 0.42 * ((time_s * 0.65) % 1.0)
                for i in range(4):
                    ang = i * (math.pi * 0.5) + time_s * 0.4
                    mb.add_box(
                        bx + math.cos(ang) * ring_r,
                        self.bobber_y + 0.02,
                        bz + math.sin(ang) * ring_r,
                        0.12,
                        0.03,
                        0.12,
                        (164, 232, 252),
                        emissive=0.25,
                    )

        elif self.state == self.CAUGHT and self.last_result is not None:
            # Celebratory 3D blocky fish leaping from the bobber toward the explorer!
            t = min(1.0, self.timer / 1.4)
            fx = self.bobber_x + (px - self.bobber_x) * (t * 0.65)
            fz = self.bobber_z + (pz - self.bobber_z) * (t * 0.65)
            fy = self.bobber_y + 0.35 + math.sin(t * math.pi) * 2.1
            sp = self.last_result.species
            sc = 0.48 + 0.28 * min(1.0, (self.last_result.size_cm - 14.0) / 90.0)
            build_fish_mesh(
                mb,
                sp,
                fx,
                fy,
                fz,
                scale=sc,
                yaw=yaw + time_s * 3.8,
                pitch=0.35 * math.cos(t * math.pi),
                is_shiny=self.last_result.is_shiny,
                time_s=time_s,
            )
            if self.last_result.is_shiny:
                for i in range(6):
                    ang = time_s * 5.0 + i * (math.pi / 3.0)
                    mb.add_box(
                        fx + math.cos(ang) * 0.62,
                        fy + 0.28 * math.sin(time_s * 7.0 + i),
                        fz + math.sin(ang) * 0.62,
                        0.11,
                        0.11,
                        0.11,
                        (255, 226, 88) if i % 2 == 0 else (238, 128, 255),
                        emissive=1.0,
                    )

        return mb.build()
