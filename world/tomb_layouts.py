"""Extensible procedural room-layout library for all roguelike tomb dungeons.

Provides theme-agnostic structural primitives (`PillarSpec`, `FocalFeatureSpec`,
`WallSconceSpec`), a weighted layout template registry covering all 9 tomb themes,
and a coarse-grid door-connectivity flood-fill so fallen pillars or off-center
focal pieces can never soft-lock a room.

Pure Python (no Ursina / Panda3D imports) so it can be unit-tested headlessly.
"""
from __future__ import annotations

from collections import deque
from dataclasses import dataclass
import math
import random

# Supported layout template IDs (shared by all tomb themes, weighted per theme).
LAYOUT_IDS: tuple[str, ...] = (
    "classic_vault",
    "split_lane_ruin",
    "shattered_stumps",
    "colonnade_nave",
    "rotunda_ring",
    "twin_flanks",
    "open_arena",
    "canal_bridge",
    "sunken_arena",
    "split_terrace",
)

LIGHTING_STYLES: tuple[str, ...] = (
    "standard",
    "wall_sconces",
    "single_hearth",
    "ruined_dim",
    "oculus_shaft",
)

LIGHTING_INTENSITY: dict[str, float] = {
    "standard": 1.00,
    "wall_sconces": 0.90,
    "single_hearth": 0.92,
    "ruined_dim": 0.78,
    "oculus_shaft": 1.08,
}

# Per-theme template weights so every tomb gets all layouts while keeping its own architectural mood.
_DEFAULT_WEIGHTS: dict[str, float] = {
    "classic_vault": 1.0,
    "split_lane_ruin": 1.9,
    "shattered_stumps": 1.3,
    "colonnade_nave": 1.3,
    "rotunda_ring": 1.1,
    "twin_flanks": 1.2,
    "open_arena": 1.0,
    "canal_bridge": 1.5,
    "sunken_arena": 1.3,
    "split_terrace": 1.3,
}

THEME_LAYOUT_WEIGHTS: dict[str, dict[str, float]] = {
    "sun_tomb": _DEFAULT_WEIGHTS,
    "echoing_caverns": {
        "classic_vault": 0.8,
        "split_lane_ruin": 2.0,
        "shattered_stumps": 1.6,
        "colonnade_nave": 0.8,
        "rotunda_ring": 1.0,
        "twin_flanks": 1.1,
        "open_arena": 1.5,
        "canal_bridge": 2.2,
        "sunken_arena": 1.6,
        "split_terrace": 1.1,
    },
    "the_ossuary": {
        "classic_vault": 0.9,
        "split_lane_ruin": 1.8,
        "shattered_stumps": 1.4,
        "colonnade_nave": 1.4,
        "rotunda_ring": 1.4,
        "twin_flanks": 1.3,
        "open_arena": 0.9,
        "canal_bridge": 1.1,
        "sunken_arena": 1.7,
        "split_terrace": 1.5,
    },
    "shattered_keep": {
        "classic_vault": 0.6,
        "split_lane_ruin": 2.6,
        "shattered_stumps": 2.1,
        "colonnade_nave": 1.0,
        "rotunda_ring": 0.8,
        "twin_flanks": 1.1,
        "open_arena": 1.1,
        "canal_bridge": 1.2,
        "sunken_arena": 1.5,
        "split_terrace": 1.6,
    },
    "smugglers_grotto": {
        "classic_vault": 0.7,
        "split_lane_ruin": 1.8,
        "shattered_stumps": 1.5,
        "colonnade_nave": 1.0,
        "rotunda_ring": 0.7,
        "twin_flanks": 1.2,
        "open_arena": 1.6,
        "canal_bridge": 2.5,
        "sunken_arena": 1.2,
        "split_terrace": 1.1,
    },
    "astral_realm": {
        "classic_vault": 0.9,
        "split_lane_ruin": 1.5,
        "shattered_stumps": 1.0,
        "colonnade_nave": 1.6,
        "rotunda_ring": 1.7,
        "twin_flanks": 1.4,
        "open_arena": 1.1,
        "canal_bridge": 1.8,
        "sunken_arena": 1.5,
        "split_terrace": 1.5,
    },
    "forsaken_chapel": {
        "classic_vault": 0.8,
        "split_lane_ruin": 1.6,
        "shattered_stumps": 1.2,
        "colonnade_nave": 2.1,
        "rotunda_ring": 1.3,
        "twin_flanks": 1.3,
        "open_arena": 0.8,
        "canal_bridge": 1.1,
        "sunken_arena": 1.3,
        "split_terrace": 2.1,
    },
    "desecrated_fane": {
        "classic_vault": 0.7,
        "split_lane_ruin": 1.9,
        "shattered_stumps": 1.4,
        "colonnade_nave": 1.6,
        "rotunda_ring": 1.5,
        "twin_flanks": 1.2,
        "open_arena": 0.9,
        "canal_bridge": 2.2,
        "sunken_arena": 1.5,
        "split_terrace": 1.6,
    },
    "crownwatch_catacombs": {
        "classic_vault": 0.8,
        "split_lane_ruin": 2.2,
        "shattered_stumps": 1.6,
        "colonnade_nave": 1.5,
        "rotunda_ring": 1.0,
        "twin_flanks": 1.5,
        "open_arena": 0.9,
        "canal_bridge": 1.6,
        "sunken_arena": 1.6,
        "split_terrace": 1.5,
    },
    "valor": {
        "classic_vault": 1.4,
        "split_lane_ruin": 0.0,
        "shattered_stumps": 0.0,
        "colonnade_nave": 2.2,
        "rotunda_ring": 1.8,
        "twin_flanks": 1.6,
        "open_arena": 1.6,
        "canal_bridge": 0.0,
        "sunken_arena": 0.0,
        "split_terrace": 1.6,
    },
}


@dataclass(frozen=True)
class PillarSpec:
    """Single architectural column in a tomb room.

    `state`:
      - ``"intact"``: full-height standing column (participates in camera cutaway).
      - ``"stump"``: shattered knee-high base (~1.1-1.6u tall, always visible).
      - ``"toppled"``: broken stump + fallen shaft lying along `fall_deg` for `fall_len` units,
        acting as a waist-high tactical barrier that blocks movement and line-of-sight.
    """

    x: float
    z: float
    state: str = "intact"
    fall_deg: float = 0.0
    fall_len: float = 3.8
    has_torch: bool = True

    def fallen_segments(self) -> tuple[tuple[float, float, float], ...]:
        """Return `(cx, cz, radius)` circle colliders approximating a toppled shaft."""
        if self.state != "toppled":
            return ()
        rad = math.radians(self.fall_deg)
        dx = math.sin(rad)
        dz = math.cos(rad)
        # Start just past the broken stump (1.25u) and step along the fallen shaft.
        steps = max(2, int(round(self.fall_len / 1.05)))
        out: list[tuple[float, float, float]] = []
        for i in range(steps):
            dist = 1.25 + (i + 0.5) * (self.fall_len / steps)
            out.append((round(self.x + dx * dist, 2), round(self.z + dz * dist, 2), 0.62))
        return tuple(out)


@dataclass(frozen=True)
class FocalFeatureSpec:
    """Room focal prop/feature placed at an arbitrary position (centered, wall-hugging, or twin)."""

    kind: str  # "mosaic" | "obelisk" | "sarcophagus" | "oasis_pool" | "idol_altar"
    x: float = 0.0
    z: float = 0.0
    rot_deg: float = 0.0
    scale: float = 1.0


@dataclass(frozen=True)
class WallSconceSpec:
    """Wall-mounted torch sconce on a perimeter wall (replaces pillar torches in some layouts)."""

    x: float
    z: float
    wall_dir: str  # "N" | "S" | "E" | "W"
    lit: bool = True


HIGH_LEDGE_Y: float = 2.35


@dataclass(frozen=True)
class GrateBarrierSpec:
    """Floor-to-ceiling iron portcullis/cage grate enclosing a doorless wall alcove.

    Blocks walking, Leap, melee swings, and mercenaries, while allowing Blink to phase
    through the front iron bars and ranged attacks/spells to fire between them.
    """

    barrier_id: str
    wall_dir: str  # "N" | "S" | "E" | "W" (the perimeter wall the alcove sits against)
    min_x: float
    max_x: float
    min_z: float
    max_z: float
    height: float = 4.2
    cell_min_x: float = 0.0
    cell_max_x: float = 0.0
    cell_min_z: float = 0.0
    cell_max_z: float = 0.0
    # Solid stone flank walls on the two sides perpendicular to the grate
    side_aabbs: tuple[tuple[float, float, float, float], ...] = ()

    def contains_cell(self, x: float, z: float, margin: float = 0.0) -> bool:
        """True when `(x, z)` lies inside the enclosed alcove behind the grate."""
        return (
            (self.cell_min_x - margin) <= x <= (self.cell_max_x + margin)
            and (self.cell_min_z - margin) <= z <= (self.cell_max_z + margin)
        )


def build_mobility_feature(
    wall_dir: str,
    kind: str,
    hx: float,
    hz: float,
    barrier_id: str = "grate_0",
) -> dict:
    """Build geometry and spawn anchors for a Leap high-ledge or Blink iron-grate alcove.

    Returns a dict with:
      - ``floor_zone``: ``FloorZoneSpec | None`` (for ``leap_ledge``)
      - ``grate_barrier``: ``GrateBarrierSpec | None`` (for ``blink_grate``)
      - ``interactive``: ``RoomInteractiveSpec | None`` (inside ``grate_latch`` for ``blink_grate``)
      - ``anchor``: ``(x, z, y, facing_deg)`` center spot facing into the room
      - ``extra_slots``: ``list[tuple[float, float, float]]`` side spots ``(x, z, y)``
      - ``footprint``: ``(min_x, max_x, min_z, max_z)`` clearing box for pillars/braziers/ore
    """
    depth = 3.2
    half_span = 2.6 if kind == "leap_ledge" else 2.4
    grate_thick = 0.36
    side_thick = 0.36

    if wall_dir == "N":
        front = round(hz - depth, 2)
        back = round(hz - 0.12, 2)
        c_min_x, c_max_x = -half_span, half_span
        c_min_z, c_max_z = front, back
        ax, az, facing = 0.0, round(hz - depth * 0.48, 2), 180.0
        extras = [(-1.35, az), (1.35, az)]
        g_bounds = (-half_span, half_span, round(front - grate_thick * 0.5, 2), round(front + grate_thick * 0.5, 2))
        sides = (
            (round(-half_span - side_thick, 2), -half_span, front, back),
            (half_span, round(half_span + side_thick, 2), front, back),
        )
        latch_pos = (round(half_span - 0.65, 2), round(front + 0.72, 2))
        footprint = (-half_span - 1.1, half_span + 1.1, front - 1.0, hz)
    elif wall_dir == "S":
        front = round(-hz + depth, 2)
        back = round(-hz + 0.12, 2)
        c_min_x, c_max_x = -half_span, half_span
        c_min_z, c_max_z = back, front
        ax, az, facing = 0.0, round(-hz + depth * 0.48, 2), 0.0
        extras = [(-1.35, az), (1.35, az)]
        g_bounds = (-half_span, half_span, round(front - grate_thick * 0.5, 2), round(front + grate_thick * 0.5, 2))
        sides = (
            (round(-half_span - side_thick, 2), -half_span, back, front),
            (half_span, round(half_span + side_thick, 2), back, front),
        )
        latch_pos = (round(half_span - 0.65, 2), round(front - 0.72, 2))
        footprint = (-half_span - 1.1, half_span + 1.1, -hz, front + 1.0)
    elif wall_dir == "E":
        front = round(hx - depth, 2)
        back = round(hx - 0.12, 2)
        c_min_x, c_max_x = front, back
        c_min_z, c_max_z = -half_span, half_span
        ax, az, facing = round(hx - depth * 0.48, 2), 0.0, -90.0
        extras = [(ax, -1.35), (ax, 1.35)]
        g_bounds = (round(front - grate_thick * 0.5, 2), round(front + grate_thick * 0.5, 2), -half_span, half_span)
        sides = (
            (front, back, round(-half_span - side_thick, 2), -half_span),
            (front, back, half_span, round(half_span + side_thick, 2)),
        )
        latch_pos = (round(front + 0.72, 2), round(half_span - 0.65, 2))
        footprint = (front - 1.0, hx, -half_span - 1.1, half_span + 1.1)
    else:  # "W"
        front = round(-hx + depth, 2)
        back = round(-hx + 0.12, 2)
        c_min_x, c_max_x = back, front
        c_min_z, c_max_z = -half_span, half_span
        ax, az, facing = round(-hx + depth * 0.48, 2), 0.0, 90.0
        extras = [(ax, -1.35), (ax, 1.35)]
        g_bounds = (round(front - grate_thick * 0.5, 2), round(front + grate_thick * 0.5, 2), -half_span, half_span)
        sides = (
            (back, front, round(-half_span - side_thick, 2), -half_span),
            (back, front, half_span, round(half_span + side_thick, 2)),
        )
        latch_pos = (round(front - 0.72, 2), round(half_span - 0.65, 2))
        footprint = (-hx, front + 1.0, -half_span - 1.1, half_span + 1.1)

    if kind == "leap_ledge":
        fz = FloorZoneSpec("high_ledge", c_min_x, c_max_x, c_min_z, c_max_z, y=HIGH_LEDGE_Y, in_water=False)
        return {
            "floor_zone": fz,
            "grate_barrier": None,
            "interactive": None,
            "anchor": (ax, az, HIGH_LEDGE_Y, facing),
            "extra_slots": [(ex, ez, HIGH_LEDGE_Y) for ex, ez in extras],
            "footprint": footprint,
        }

    gb = GrateBarrierSpec(
        barrier_id=barrier_id,
        wall_dir=wall_dir,
        min_x=g_bounds[0],
        max_x=g_bounds[1],
        min_z=g_bounds[2],
        max_z=g_bounds[3],
        height=4.2,
        cell_min_x=c_min_x,
        cell_max_x=c_max_x,
        cell_min_z=c_min_z,
        cell_max_z=c_max_z,
        side_aabbs=sides,
    )
    latch = RoomInteractiveSpec("grate_latch", latch_pos[0], latch_pos[1], "Unbar Iron Grate")
    return {
        "floor_zone": None,
        "grate_barrier": gb,
        "interactive": latch,
        "anchor": (ax, az, 0.0, facing),
        "extra_slots": [(ex, ez, 0.0) for ex, ez in extras],
        "footprint": footprint,
    }


@dataclass(frozen=True)
class FloorZoneSpec:
    """Axis-aligned floor elevation or water-channel zone.

    Evaluated sequentially by `sample_floor_zones`: later zones (e.g. a `"bridge"`
    crossing a `"water_channel"`, or `"stairs"` ramping onto a `"terrace"`) override
    earlier ones. Costs only a few float comparisons per `sample_ground` call and
    batches into static room geometry with zero extra draw calls.
    """

    kind: str  # "water_channel" | "bridge" | "terrace" | "high_ledge" | "sunken_pit" | "stairs"
    min_x: float
    max_x: float
    min_z: float
    max_z: float
    y: float = 0.0
    in_water: bool = False
    ramp_axis: str = ""  # "", "N", "S", "E", "W" (direction of upward slope for stairs)
    y_low: float = 0.0
    y_high: float = 0.0


def sample_floor_zones(
    x: float,
    z: float,
    zones: tuple[FloorZoneSpec, ...] | list[FloorZoneSpec],
) -> tuple[float, bool]:
    """Return `(floor_y, in_water)` from a room's ordered `FloorZoneSpec` list."""
    floor_y = 0.0
    in_water = False
    for zn in zones:
        if zn.min_x <= x <= zn.max_x and zn.min_z <= z <= zn.max_z:
            if zn.kind == "stairs" and zn.ramp_axis:
                if zn.ramp_axis == "N":
                    span = max(1e-4, zn.max_z - zn.min_z)
                    t = (z - zn.min_z) / span
                elif zn.ramp_axis == "S":
                    span = max(1e-4, zn.max_z - zn.min_z)
                    t = (zn.max_z - z) / span
                elif zn.ramp_axis == "E":
                    span = max(1e-4, zn.max_x - zn.min_x)
                    t = (x - zn.min_x) / span
                else:
                    span = max(1e-4, zn.max_x - zn.min_x)
                    t = (zn.max_x - x) / span
                t = max(0.0, min(1.0, t))
                floor_y = zn.y_low + (zn.y_high - zn.y_low) * t
                in_water = False
            else:
                floor_y = zn.y
                in_water = zn.in_water
    return floor_y, in_water


@dataclass(frozen=True)
class WallFeatureSpec:
    """Architectural feature inset on a doorless perimeter wall (batched into its cutaway wall mesh)."""

    wall_dir: str  # "N" | "S" | "E" | "W"
    kind: str      # "burial_niches" | "wall_breach" | "crypt_grate" | "blind_arcade"
    offset: float = 0.0


SHAPE_PROFILES: tuple[str, ...] = (
    "square",
    "wide_hall",
    "long_corridor",
    "cramped_crypt",
)

WALL_FEATURE_KINDS: tuple[str, ...] = (
    "burial_niches",
    "wall_breach",
    "crypt_grate",
    "blind_arcade",
)

_THEME_WALL_FEATURES: dict[str, tuple[str, ...]] = {
    "sun_tomb": ("burial_niches", "blind_arcade", "wall_breach"),
    "echoing_caverns": ("wall_breach", "crypt_grate", "burial_niches"),
    "the_ossuary": ("burial_niches", "wall_breach", "blind_arcade"),
    "shattered_keep": ("wall_breach", "crypt_grate", "blind_arcade"),
    "smugglers_grotto": ("wall_breach", "crypt_grate"),
    "astral_realm": ("blind_arcade", "crypt_grate"),
    "forsaken_chapel": ("blind_arcade", "burial_niches", "crypt_grate"),
    "desecrated_fane": ("blind_arcade", "crypt_grate", "wall_breach"),
    "crownwatch_catacombs": ("burial_niches", "crypt_grate", "wall_breach"),
    "valor": (),
}


def choose_room_shape(
    *,
    room_id: int,
    archetype: str,
    theme: str,
    depth: int,
    max_depth: int,
    doors: dict[str, int],
    base_hx: float,
    base_hz: float,
    seed: int,
) -> tuple[float, float, str]:
    """Choose varied room proportions `(hx, hz, shape_profile)` for any tomb room.

    Preserves Room 0 (`entry_vestibule`), the final `sun_sanctum`, and `smugglers_grotto`'s
    existing alternating corridor cadence while breaking the 10x10 square box across all
    other tomb themes with zero runtime cost.
    """
    if archetype in ("entry_vestibule", "sun_sanctum") or room_id == 0:
        return base_hx, base_hz, "square"
    if theme == "smugglers_grotto":
        return base_hx, base_hz, "long_corridor"

    theme_hash = sum((i + 1) * ord(ch) for i, ch in enumerate(theme))
    rng = random.Random(seed * 6151 + room_id * 197 + theme_hash * 29)
    prog = float(depth) / max(1.0, float(max_depth))

    # Deeper pre-sanctum rooms lean toward grand wide/long halls; mid-depth adds cramped crypts
    if prog > 0.72:
        weights = {"square": 1.2, "wide_hall": 1.8, "long_corridor": 1.5, "cramped_crypt": 0.4}
    elif prog <= 0.34:
        weights = {"square": 1.6, "wide_hall": 1.2, "long_corridor": 1.2, "cramped_crypt": 0.9}
    else:
        weights = {"square": 1.2, "wide_hall": 1.3, "long_corridor": 1.4, "cramped_crypt": 1.3}

    profile = _weighted_choice(rng, weights)
    ns_doors = ("N" in doors) or ("S" in doors)
    ew_doors = ("E" in doors) or ("W" in doors)

    if profile == "long_corridor":
        # Align long axis with primary doors
        if ew_doors and not ns_doors:
            return round(rng.uniform(12.2, 13.6), 1), round(rng.uniform(7.8, 8.8), 1), profile
        if ns_doors and not ew_doors:
            return round(rng.uniform(7.8, 8.8), 1), round(rng.uniform(12.2, 13.6), 1), profile
        if rng.random() < 0.5:
            return round(rng.uniform(7.8, 8.8), 1), round(rng.uniform(12.2, 13.6), 1), profile
        return round(rng.uniform(12.2, 13.6), 1), round(rng.uniform(7.8, 8.8), 1), profile

    if profile == "wide_hall":
        if rng.random() < 0.55:
            return round(rng.uniform(12.4, 13.8), 1), round(rng.uniform(8.8, 10.2), 1), profile
        return round(rng.uniform(8.8, 10.2), 1), round(rng.uniform(12.4, 13.8), 1), profile

    if profile == "cramped_crypt":
        return round(rng.uniform(7.8, 8.8), 1), round(rng.uniform(7.8, 8.8), 1), profile

    return base_hx, base_hz, "square"


@dataclass
class RoomInteractiveSpec:
    """Lightweight event-driven interactive prop inside a tomb room (zero per-frame cost)."""

    kind: str  # "camp_journal" | "cold_shrine" | "alcove_lever" | "grate_latch"
    x: float
    z: float
    label: str
    activated: bool = False


@dataclass(frozen=True)
class RoomLayoutResult:
    """Complete generated architectural layout for one tomb room."""

    layout_id: str
    pillars: tuple[PillarSpec, ...]
    braziers: tuple[tuple[float, float], ...]
    wall_sconces: tuple[WallSconceSpec, ...]
    focal_features: tuple[FocalFeatureSpec, ...]
    lighting_style: str
    light_mult: float
    floor_zones: tuple[FloorZoneSpec, ...] = ()
    spawn_slots: tuple[tuple[float, float], ...] = ()
    support_slot: tuple[float, float] | None = None
    wall_features: tuple[WallFeatureSpec, ...] = ()
    shape_profile: str = "square"
    interactives: tuple[RoomInteractiveSpec, ...] = ()


def _door_anchor(direction: str, hx: float, hz: float) -> tuple[float, float]:
    if direction == "N":
        return (0.0, hz - 1.55)
    if direction == "S":
        return (0.0, -hz + 1.55)
    if direction == "E":
        return (hx - 1.55, 0.0)
    return (-hx + 1.55, 0.0)


def _is_clear_of_doors(
    x: float,
    z: float,
    hx: float,
    hz: float,
    doors: dict[str, int],
    clearance: float = 3.1,
) -> bool:
    c2 = clearance * clearance
    for d in doors:
        dx_w, dz_w = _door_anchor(d, hx, hz)
        if (x - dx_w) ** 2 + (z - dz_w) ** 2 < c2:
            return False
    return True


def collect_layout_colliders(
    pillars: tuple[PillarSpec, ...] | list[PillarSpec],
    braziers: tuple[tuple[float, float], ...] | list[tuple[float, float]],
    focal_features: tuple[FocalFeatureSpec, ...] | list[FocalFeatureSpec],
) -> list[tuple[float, float, float]]:
    """Single source of truth for `(x, z, radius)` colliders produced by a room layout."""
    cols: list[tuple[float, float, float]] = []
    for p in pillars:
        cols.append((p.x, p.z, 0.88))
        if p.state == "toppled":
            cols.extend(p.fallen_segments())
    for bx, bz in braziers:
        cols.append((bx, bz, 0.55))
    for feat in focal_features:
        sc = float(feat.scale)
        if feat.kind == "obelisk":
            cols.append((feat.x, feat.z, round(1.25 * sc, 2)))
        elif feat.kind == "idol_altar":
            cols.append((feat.x, feat.z, round(1.10 * sc, 2)))
        elif feat.kind == "sarcophagus":
            cols.append((feat.x, feat.z, round(1.35 * sc, 2)))
        elif feat.kind == "fallen_statue":
            cols.append((feat.x, feat.z, round(1.15 * sc, 2)))
        elif feat.kind == "explorer_camp":
            cols.append((feat.x, feat.z, round(0.82 * sc, 2)))
    return cols


def verify_doors_connected(
    hx: float,
    hz: float,
    doors: dict[str, int],
    colliders: list[tuple[float, float, float]],
    extra_targets: tuple[tuple[float, float], ...] = (),
    step: float = 0.9,
    actor_radius: float = 0.45,
) -> bool:
    """Return True if all active doors (and optional targets) are mutually reachable via 4-way BFS."""
    if not doors:
        return True
    margin = 0.75
    min_x, max_x = -hx + margin, hx - margin
    min_z, max_z = -hz + margin, hz - margin
    nx = max(3, int(round((max_x - min_x) / step)) + 1)
    nz = max(3, int(round((max_z - min_z) / step)) + 1)

    def to_cell(x: float, z: float) -> tuple[int, int]:
        ix = max(0, min(nx - 1, int(round((x - min_x) / step))))
        iz = max(0, min(nz - 1, int(round((z - min_z) / step))))
        return (ix, iz)

    blocked: set[tuple[int, int]] = set()
    for ix in range(nx):
        cx = min_x + ix * step
        for iz in range(nz):
            cz = min_z + iz * step
            for ox, oz, r in colliders:
                lim = r + actor_radius
                if (cx - ox) ** 2 + (cz - oz) ** 2 < lim * lim:
                    blocked.add((ix, iz))
                    break

    anchors = [_door_anchor(d, hx, hz) for d in doors]
    anchors.extend(extra_targets)
    cells = [to_cell(ax, az) for ax, az in anchors]

    # Ensure each door anchor cell (or an immediate neighbor) is walkable
    resolved_cells: list[tuple[int, int]] = []
    for c in cells:
        if c not in blocked:
            resolved_cells.append(c)
            continue
        found = None
        for ddx, ddz in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            nc = (c[0] + ddx, c[1] + ddz)
            if 0 <= nc[0] < nx and 0 <= nc[1] < nz and nc not in blocked:
                found = nc
                break
        if found is None:
            return False
        resolved_cells.append(found)

    start = resolved_cells[0]
    visited: set[tuple[int, int]] = {start}
    q: deque[tuple[int, int]] = deque([start])
    while q:
        ix, iz = q.popleft()
        for ddx, ddz in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            nix, niz = ix + ddx, iz + ddz
            if 0 <= nix < nx and 0 <= niz < nz and (nix, niz) not in blocked and (nix, niz) not in visited:
                visited.add((nix, niz))
                q.append((nix, niz))

    for target_cell in resolved_cells[1:]:
        if target_cell not in visited:
            return False
    # For single-door rooms, also require that the walkable area isn't sealed off near the doorway
    if len(doors) == 1 and len(visited) < max(12, int(nx * nz * 0.35)):
        return False
    return True


def _weighted_choice(rng: random.Random, weights: dict[str, float]) -> str:
    total = sum(max(0.0, w) for w in weights.values())
    if total <= 0.0:
        return "classic_vault"
    pick = rng.random() * total
    acc = 0.0
    for key, w in weights.items():
        acc += max(0.0, w)
        if pick <= acc:
            return key
    return "classic_vault"


def _build_wall_sconces(
    hx: float,
    hz: float,
    doors: dict[str, int],
    max_sconces: int,
    rng: random.Random,
    lit: bool = True,
) -> tuple[WallSconceSpec, ...]:
    """Place up to `max_sconces` sconces along perimeter walls, safely clear of doorways."""
    candidates: list[WallSconceSpec] = []
    # Prefer doorless walls first (centered or twin sconces), then flank doors on open spans
    wall_order = ["N", "S", "E", "W"]
    rng.shuffle(wall_order)
    doorless = [w for w in wall_order if w not in doors]
    with_doors = [w for w in wall_order if w in doors]

    for w in doorless:
        if w in ("N", "S"):
            wz = hz - 0.52 if w == "N" else -hz + 0.52
            off = min(4.2, hx * 0.44)
            candidates.append(WallSconceSpec(round(-off, 2), round(wz, 2), w, lit=lit))
            candidates.append(WallSconceSpec(round(off, 2), round(wz, 2), w, lit=lit))
        else:
            wx = hx - 0.52 if w == "E" else -hx + 0.52
            off = min(4.2, hz * 0.44)
            candidates.append(WallSconceSpec(round(wx, 2), round(-off, 2), w, lit=lit))
            candidates.append(WallSconceSpec(round(wx, 2), round(off, 2), w, lit=lit))

    for w in with_doors:
        if w in ("N", "S") and hx >= 7.5:
            wz = hz - 0.52 if w == "N" else -hz + 0.52
            off = min(5.4, hx - 2.4)
            candidates.append(WallSconceSpec(round(-off, 2), round(wz, 2), w, lit=lit))
            candidates.append(WallSconceSpec(round(off, 2), round(wz, 2), w, lit=lit))
        elif w in ("E", "W") and hz >= 7.5:
            wx = hx - 0.52 if w == "E" else -hx + 0.52
            off = min(5.4, hz - 2.4)
            candidates.append(WallSconceSpec(round(wx, 2), round(-off, 2), w, lit=lit))
            candidates.append(WallSconceSpec(round(wx, 2), round(off, 2), w, lit=lit))

    return tuple(candidates[:max_sconces])


def _pick_wall_apse_pos(
    hx: float,
    hz: float,
    doors: dict[str, int],
    feat_kind: str,
    rng: random.Random,
) -> tuple[float, float, float] | None:
    """Pick an off-center position near a doorless wall for a shrine/sarcophagus/pool, or None."""
    doorless = [w for w in ("N", "S", "E", "W") if w not in doors]
    if not doorless:
        return None
    wall = rng.choice(doorless)
    inset = 3.2 if feat_kind == "oasis_pool" else 2.6
    if wall == "N":
        return (0.0, round(hz - inset, 2), 0.0)
    if wall == "S":
        return (0.0, round(-hz + inset, 2), 180.0)
    if wall == "E":
        return (round(hx - inset, 2), 0.0, 90.0)
    return (round(-hx + inset, 2), 0.0, -90.0)


def _try_topple_pillar(
    px: float,
    pz: float,
    hx: float,
    hz: float,
    doors: dict[str, int],
    existing_pillars: list[PillarSpec],
    focal_features: list[FocalFeatureSpec],
    rng: random.Random,
) -> PillarSpec:
    """Attempt to topple a pillar into an angled mid-room barrier while preserving door reachability."""
    # Bias fall direction generally inward toward the room interior so it creates a real lane divider
    inward_deg = math.degrees(math.atan2(-px, -pz))
    candidate_offsets = [0.0, 28.0, -28.0, 58.0, -58.0, 90.0, -90.0]
    rng.shuffle(candidate_offsets[1:])
    fall_len = round(rng.uniform(3.4, 4.4), 2)

    for off in candidate_offsets:
        ang = round((inward_deg + off) % 360.0, 1)
        cand = PillarSpec(px, pz, state="toppled", fall_deg=ang, fall_len=fall_len, has_torch=False)
        segs = cand.fallen_segments()
        # 1. Stay inside room walls and clear of doors
        valid = True
        for sx, sz, sr in segs:
            if abs(sx) > hx - 1.25 or abs(sz) > hz - 1.25:
                valid = False
                break
            if not _is_clear_of_doors(sx, sz, hx, hz, doors, clearance=2.55):
                valid = False
                break
            # Avoid intersecting other pillar bases
            for op in existing_pillars:
                if (sx - op.x) ** 2 + (sz - op.z) ** 2 < (sr + 1.05) ** 2:
                    valid = False
                    break
            if not valid:
                break
            # Avoid smashing directly through solid focal pieces or pools
            for ff in focal_features:
                if ff.kind == "mosaic":
                    continue
                clear_r = (2.6 if ff.kind == "oasis_pool" else 1.75) * ff.scale
                if (sx - ff.x) ** 2 + (sz - ff.z) ** 2 < (sr + clear_r) ** 2:
                    valid = False
                    break
            if not valid:
                break
        if not valid:
            continue

        # 2. Verify all doors remain connected with this fallen pillar in place
        test_cols = collect_layout_colliders(existing_pillars + [cand], (), focal_features)
        if verify_doors_connected(hx, hz, doors, test_cols):
            return cand

    # Fallback: broken knee-high stump
    return PillarSpec(px, pz, state="stump", has_torch=False)


def _build_wall_features(
    theme: str,
    doors: dict[str, int],
    rng: random.Random,
    max_features: int = 2,
) -> tuple[WallFeatureSpec, ...]:
    """Place 1-2 recessed architectural features on doorless perimeter walls."""
    doorless = [w for w in ("N", "S", "E", "W") if w not in doors]
    if not doorless:
        return ()
    rng.shuffle(doorless)
    pool = _THEME_WALL_FEATURES.get(theme, ("burial_niches", "wall_breach", "blind_arcade"))
    if not pool:
        return ()
    count = min(len(doorless), max_features, 1 if rng.random() < 0.45 else 2)
    out: list[WallFeatureSpec] = []
    for w in doorless[:count]:
        out.append(WallFeatureSpec(wall_dir=w, kind=rng.choice(pool), offset=0.0))
    return tuple(out)


def generate_room_layout(
    *,
    room_id: int,
    archetype: str,
    theme: str,
    hx: float,
    hz: float,
    doors: dict[str, int],
    default_center_feature: str,
    seed: int,
    depth: int = 1,
    max_depth: int = 6,
    shape_profile: str = "square",
) -> RoomLayoutResult:
    """Generate a deterministic, door-reachable room layout for any tomb room.

    Uses a dedicated RNG seeded from `(seed, room_id, theme)` so it never perturbs
    the dungeon's monster/chest/graph RNG stream.
    """
    is_astral = theme == "astral_realm"

    # Room 0 (Entry Vestibule) and Boss/Idol Sun Sanctum keep their signature framing
    if archetype == "entry_vestibule":
        px_off = min(5.4, hx - 4.4)
        pz_vals = (-4.4, 4.4) if hz < 11.0 else (-4.8, 0.0, 4.8)
        pillars: list[PillarSpec] = []
        for px in (-px_off, px_off):
            for pz in pz_vals:
                if _is_clear_of_doors(px, pz, hx, hz, doors, clearance=3.1):
                    pillars.append(PillarSpec(round(px, 2), round(pz, 2), "intact", has_torch=not is_astral))
        bx_off = min(3.4, hx - 5.6)
        bz_off = min(3.4, hz - 5.6)
        braziers = (
            []
            if is_astral
            else [
                (round(bx, 2), round(bz, 2))
                for bx, bz in ((-bx_off, -bz_off), (bx_off, bz_off))
                if _is_clear_of_doors(bx, bz, hx, hz, doors, clearance=3.0)
            ]
        )
        return RoomLayoutResult(
            layout_id="classic_vault",
            pillars=tuple(pillars),
            braziers=tuple(braziers),
            wall_sconces=(),
            focal_features=(FocalFeatureSpec(default_center_feature, 0.0, 0.0),) if default_center_feature != "none" else (),
            lighting_style="standard",
            light_mult=1.0,
        )

    if archetype == "sun_sanctum":
        pillars = []
        for px in (-6.8, 6.8):
            for pz in (-5.8, 5.8):
                if _is_clear_of_doors(px, pz, hx, hz, doors, clearance=3.1):
                    pillars.append(PillarSpec(round(px, 2), round(pz, 2), "intact", has_torch=not is_astral))
        braziers = [] if is_astral else [(-3.0, 2.8), (3.0, 2.8), (-3.0, -2.8), (3.0, -2.8)]
        return RoomLayoutResult(
            layout_id="classic_vault",
            pillars=tuple(pillars),
            braziers=tuple(braziers),
            wall_sconces=(),
            focal_features=(FocalFeatureSpec("idol_altar", 0.0, 0.0),),
            lighting_style="standard",
            light_mult=1.0,
        )

    # Dedicated RNG so dungeon monster/chest generation stays 100% deterministic and unchanged
    theme_hash = sum((i + 1) * ord(ch) for i, ch in enumerate(theme))
    rng = random.Random(seed * 7919 + room_id * 131 + theme_hash * 17)

    base_weights = dict(THEME_LAYOUT_WEIGHTS.get(theme, _DEFAULT_WEIGHTS))

    # Depth-based pacing across the 25-room graph (#5):
    # shallow rooms = approachable halls; mid-depth = tactical ruins/pits; deep pre-sanctum = ceremonial
    prog = float(depth) / max(1.0, float(max_depth))
    if prog <= 0.34:
        for k in ("classic_vault", "open_arena", "canal_bridge", "twin_flanks"):
            if k in base_weights:
                base_weights[k] *= 1.35
        for k in ("split_lane_ruin", "sunken_arena"):
            if k in base_weights:
                base_weights[k] *= 0.75
    elif prog <= 0.72:
        for k in ("split_lane_ruin", "shattered_stumps", "sunken_arena", "canal_bridge"):
            if k in base_weights:
                base_weights[k] *= 1.35
    else:
        for k in ("colonnade_nave", "split_terrace", "rotunda_ring"):
            if k in base_weights:
                base_weights[k] *= 1.60
        for k in ("open_arena", "classic_vault"):
            if k in base_weights:
                base_weights[k] *= 0.70

    # Harmonize layout weights with room shape_profile (#1)
    if shape_profile == "long_corridor":
        base_weights["colonnade_nave"] = base_weights.get("colonnade_nave", 1.0) * 1.8
        base_weights["canal_bridge"] = base_weights.get("canal_bridge", 1.0) * 1.6
        base_weights["rotunda_ring"] = 0.0
    elif shape_profile == "cramped_crypt":
        base_weights["shattered_stumps"] = base_weights.get("shattered_stumps", 1.0) * 1.6
        base_weights["split_lane_ruin"] = base_weights.get("split_lane_ruin", 1.0) * 1.4
        base_weights["open_arena"] = base_weights.get("open_arena", 1.0) * 1.4
        base_weights["rotunda_ring"] = 0.0
        base_weights["sunken_arena"] = 0.0
    elif shape_profile == "wide_hall":
        base_weights["split_terrace"] = base_weights.get("split_terrace", 1.0) * 1.6
        base_weights["twin_flanks"] = base_weights.get("twin_flanks", 1.0) * 1.5
        base_weights["canal_bridge"] = base_weights.get("canal_bridge", 1.0) * 1.4

    layout_id = _weighted_choice(rng, base_weights)

    # Choose floor zones (C: water channels + bridges, sunken arena pit, split-level terrace)
    floor_zones: list[FloorZoneSpec] = []
    terrace_wall: str | None = None
    canal_ew: bool = True

    if layout_id == "split_terrace":
        doorless = [w for w in ("N", "S", "E", "W") if w not in doors]
        if not doorless:
            layout_id = "sunken_arena"
        else:
            terrace_wall = rng.choice(doorless)
            if terrace_wall == "N":
                edge = round(hz * 0.22, 2)
                floor_zones.append(FloorZoneSpec("terrace", -hx + 0.1, hx - 0.1, edge, hz - 0.1, y=0.48))
                floor_zones.append(FloorZoneSpec("stairs", -1.9, 1.9, edge - 1.5, edge + 0.1, ramp_axis="N", y_low=0.0, y_high=0.48))
            elif terrace_wall == "S":
                edge = round(-hz * 0.22, 2)
                floor_zones.append(FloorZoneSpec("terrace", -hx + 0.1, hx - 0.1, -hz + 0.1, edge, y=0.48))
                floor_zones.append(FloorZoneSpec("stairs", -1.9, 1.9, edge - 0.1, edge + 1.5, ramp_axis="S", y_low=0.0, y_high=0.48))
            elif terrace_wall == "E":
                edge = round(hx * 0.22, 2)
                floor_zones.append(FloorZoneSpec("terrace", edge, hx - 0.1, -hz + 0.1, hz - 0.1, y=0.48))
                floor_zones.append(FloorZoneSpec("stairs", edge - 1.5, edge + 0.1, -1.9, 1.9, ramp_axis="E", y_low=0.0, y_high=0.48))
            else:
                edge = round(-hx * 0.22, 2)
                floor_zones.append(FloorZoneSpec("terrace", -hx + 0.1, edge, -hz + 0.1, hz - 0.1, y=0.48))
                floor_zones.append(FloorZoneSpec("stairs", edge - 0.1, edge + 1.5, -1.9, 1.9, ramp_axis="W", y_low=0.0, y_high=0.48))

    if layout_id == "canal_bridge":
        # Cut perpendicular to the primary door axis so the player crosses the bridge(s)
        canal_ew = (("N" in doors or "S" in doors) and not ("E" in doors and "W" in doors)) or (hz >= hx)
        if canal_ew:
            floor_zones.append(FloorZoneSpec("water_channel", -hx + 0.1, hx - 0.1, -1.45, 1.45, y=-0.22, in_water=(not is_astral)))
            if rng.random() < 0.50 and hx >= 9.6:
                off = round(min(4.0, hx - 4.4), 2)
                floor_zones.append(FloorZoneSpec("bridge", -off - 1.2, -off + 1.2, -1.65, 1.65, y=0.06, in_water=False))
                floor_zones.append(FloorZoneSpec("bridge", off - 1.2, off + 1.2, -1.65, 1.65, y=0.06, in_water=False))
            else:
                floor_zones.append(FloorZoneSpec("bridge", -1.55, 1.55, -1.65, 1.65, y=0.06, in_water=False))
        else:
            floor_zones.append(FloorZoneSpec("water_channel", -1.45, 1.45, -hz + 0.1, hz - 0.1, y=-0.22, in_water=(not is_astral)))
            if rng.random() < 0.50 and hz >= 9.6:
                off = round(min(4.0, hz - 4.4), 2)
                floor_zones.append(FloorZoneSpec("bridge", -1.65, 1.65, -off - 1.2, -off + 1.2, y=0.06, in_water=False))
                floor_zones.append(FloorZoneSpec("bridge", -1.65, 1.65, off - 1.2, off + 1.2, y=0.06, in_water=False))
            else:
                floor_zones.append(FloorZoneSpec("bridge", -1.65, 1.65, -1.55, 1.55, y=0.06, in_water=False))

    elif layout_id == "sunken_arena":
        # Outer rim stays flush at y=0.0 with all doorways; central bowl drops to y=-0.42 with stone stairs
        pit_hx = round(max(3.4, hx - 3.6), 2)
        pit_hz = round(max(3.4, hz - 3.6), 2)
        floor_zones.append(FloorZoneSpec("sunken_pit", -pit_hx, pit_hx, -pit_hz, pit_hz, y=-0.42, in_water=False))
        # Wide stair ramps on N/S (and E/W when room is wide enough)
        floor_zones.append(FloorZoneSpec("stairs", -1.6, 1.6, pit_hz - 1.2, pit_hz + 0.15, ramp_axis="N", y_low=-0.42, y_high=0.0))
        floor_zones.append(FloorZoneSpec("stairs", -1.6, 1.6, -pit_hz - 0.15, -pit_hz + 1.2, ramp_axis="S", y_low=-0.42, y_high=0.0))
        if pit_hx >= 4.2:
            floor_zones.append(FloorZoneSpec("stairs", pit_hx - 1.2, pit_hx + 0.15, -1.6, 1.6, ramp_axis="E", y_low=-0.42, y_high=0.0))
            floor_zones.append(FloorZoneSpec("stairs", -pit_hx - 0.15, -pit_hx + 1.2, -1.6, 1.6, ramp_axis="W", y_low=-0.42, y_high=0.0))

    # Choose focal features (D: centered, wall-hugging apse, twin flanks, vignettes, or open negative space)
    focal_features: list[FocalFeatureSpec] = []
    if layout_id == "open_arena":
        roll_v = rng.random()
        if roll_v < 0.28 and not is_astral:
            # Abandoned explorer's camp vignette tucked slightly off-center
            cx = round(rng.choice((-2.2, 2.2)), 2)
            cz = round(rng.choice((-1.8, 1.8)), 2)
            if _is_clear_of_doors(cx, cz, hx, hz, doors, clearance=3.0):
                focal_features.append(FocalFeatureSpec("explorer_camp", cx, cz, rot_deg=round(rng.uniform(-35, 35), 1)))
        elif roll_v < 0.56 and theme in ("crownwatch_catacombs", "shattered_keep", "desecrated_fane", "smugglers_grotto"):
            focal_features.append(FocalFeatureSpec("floor_grate", 0.0, 0.0, scale=1.0))
        elif roll_v < 0.78:
            focal_features.append(FocalFeatureSpec("ritual_sigil", 0.0, 0.0, scale=1.0))
        elif default_center_feature == "mosaic":
            focal_features.append(FocalFeatureSpec("mosaic", 0.0, 0.0, scale=1.0))
    elif layout_id == "canal_bridge":
        # Keep the canal clear; optionally place a shrine/sarcophagus on a dry doorless bank
        if default_center_feature not in ("none", "oasis_pool") and rng.random() < 0.55:
            apse = _pick_wall_apse_pos(hx, hz, doors, default_center_feature, rng)
            if apse is not None:
                ax, az, arot = apse
                _fy, in_w = sample_floor_zones(ax, az, floor_zones)
                if not in_w:
                    focal_features.append(FocalFeatureSpec(default_center_feature, ax, az, rot_deg=arot, scale=0.88))
    elif layout_id == "sunken_arena":
        roll_sa = rng.random()
        if roll_sa < 0.35:
            focal_features.append(FocalFeatureSpec("ritual_sigil", 0.0, 0.0, scale=1.0))
        elif roll_sa < 0.65 and theme in ("crownwatch_catacombs", "shattered_keep", "desecrated_fane", "smugglers_grotto"):
            focal_features.append(FocalFeatureSpec("floor_grate", 0.0, 0.0, scale=0.95))
        elif default_center_feature == "mosaic":
            focal_features.append(FocalFeatureSpec("mosaic", 0.0, 0.0, scale=0.92))
    elif layout_id == "split_terrace" and terrace_wall is not None:
        feat_kind = default_center_feature if default_center_feature not in ("none", "oasis_pool") else "sarcophagus"
        if terrace_wall == "N":
            focal_features.append(FocalFeatureSpec(feat_kind, 0.0, round(hz * 0.60, 2), rot_deg=0.0, scale=0.90))
        elif terrace_wall == "S":
            focal_features.append(FocalFeatureSpec(feat_kind, 0.0, round(-hz * 0.60, 2), rot_deg=180.0, scale=0.90))
        elif terrace_wall == "E":
            focal_features.append(FocalFeatureSpec(feat_kind, round(hx * 0.60, 2), 0.0, rot_deg=90.0, scale=0.90))
        else:
            focal_features.append(FocalFeatureSpec(feat_kind, round(-hx * 0.60, 2), 0.0, rot_deg=-90.0, scale=0.90))
    elif layout_id == "twin_flanks":
        # Two smaller flanking features along the axis perpendicular to the main door axis
        ns_doors = ("N" in doors) or ("S" in doors)
        ew_doors = ("E" in doors) or ("W" in doors)
        twin_kind = default_center_feature if default_center_feature in ("sarcophagus", "obelisk", "oasis_pool") else rng.choice(("sarcophagus", "obelisk"))
        if ns_doors and not ew_doors:
            off_x = round(min(4.6, hx - 3.6), 2)
            cands = [(-off_x, 0.0, 0.0), (off_x, 0.0, 0.0)]
        elif ew_doors and not ns_doors:
            off_z = round(min(4.6, hz - 3.6), 2)
            cands = [(0.0, -off_z, 90.0), (0.0, off_z, 90.0)]
        else:
            off_x = round(min(4.2, hx - 3.8), 2)
            off_z = round(min(3.8, hz - 3.8), 2)
            cands = [(-off_x, -off_z, 0.0), (off_x, off_z, 0.0)]
        for fx, fz, frot in cands:
            if _is_clear_of_doors(fx, fz, hx, hz, doors, clearance=2.8):
                focal_features.append(FocalFeatureSpec(twin_kind, fx, fz, rot_deg=frot, scale=0.76))
    elif layout_id in ("colonnade_nave", "split_lane_ruin") and default_center_feature != "none":
        # 60% chance to push the focal piece against a doorless wall (mini-shrine/apse)
        apse = _pick_wall_apse_pos(hx, hz, doors, default_center_feature, rng) if rng.random() < 0.60 else None
        if apse is not None:
            ax, az, arot = apse
            focal_features.append(FocalFeatureSpec(default_center_feature, ax, az, rot_deg=arot, scale=0.92))
        elif layout_id == "colonnade_nave" or rng.random() < 0.55:
            focal_features.append(FocalFeatureSpec(default_center_feature, 0.0, 0.0))
    else:
        if default_center_feature != "none":
            if layout_id == "shattered_stumps" and rng.random() < 0.38:
                focal_features.append(
                    FocalFeatureSpec("fallen_statue", 0.0, 0.0, rot_deg=round(rng.uniform(-45, 45), 1), scale=0.95)
                )
            elif layout_id == "rotunda_ring" and rng.random() < 0.35:
                focal_features.append(FocalFeatureSpec("ritual_sigil", 0.0, 0.0, scale=1.05))
            elif layout_id == "shattered_stumps" and rng.random() < 0.30:
                pass
            else:
                focal_features.append(FocalFeatureSpec(default_center_feature, 0.0, 0.0))

    # Choose lighting style (E)
    if is_astral:
        lighting_style = "standard"
    elif layout_id == "split_lane_ruin":
        lighting_style = rng.choice(("ruined_dim", "ruined_dim", "wall_sconces"))
    elif layout_id == "shattered_stumps":
        lighting_style = rng.choice(("wall_sconces", "ruined_dim", "oculus_shaft"))
    elif layout_id == "open_arena":
        lighting_style = rng.choice(("wall_sconces", "single_hearth", "oculus_shaft"))
    elif layout_id == "rotunda_ring":
        lighting_style = rng.choice(("single_hearth", "oculus_shaft", "standard"))
    elif layout_id == "twin_flanks":
        lighting_style = rng.choice(("wall_sconces", "standard", "single_hearth"))
    elif layout_id == "canal_bridge":
        lighting_style = rng.choice(("wall_sconces", "standard", "oculus_shaft"))
    elif layout_id == "sunken_arena":
        lighting_style = rng.choice(("wall_sconces", "oculus_shaft", "standard"))
    elif layout_id == "split_terrace":
        lighting_style = rng.choice(("standard", "wall_sconces", "single_hearth"))
    else:
        lighting_style = rng.choice(("standard", "standard", "wall_sconces", "single_hearth"))

    # Helper to test if a pillar coordinate overlaps any focal feature
    def _clear_of_focals(px: float, pz: float) -> bool:
        for ff in focal_features:
            if ff.kind in ("mosaic", "ritual_sigil", "floor_grate"):
                continue
            min_d = (3.1 if ff.kind == "oasis_pool" else 2.2) * ff.scale
            if (px - ff.x) ** 2 + (pz - ff.z) ** 2 < min_d * min_d:
                return False
        return True

    # Build pillar arrangement (A)
    pillars = []
    px_off = round(min(5.2, hx - 3.8), 2)
    pz_off = round(min(5.2, hz - 3.8), 2)
    corner_grid = [(-px_off, -pz_off), (px_off, -pz_off), (-px_off, pz_off), (px_off, pz_off)]

    if layout_id == "open_arena":
        pillars = []

    elif layout_id == "classic_vault":
        # Classic 4-corner or 3-corner asymmetric (missing 1 pillar)
        cands = list(corner_grid)
        if rng.random() < 0.35 and len(cands) == 4:
            cands.pop(rng.randrange(len(cands)))
        for px, pz in cands:
            if _is_clear_of_doors(px, pz, hx, hz, doors, clearance=3.1) and _clear_of_focals(px, pz):
                pillars.append(PillarSpec(px, pz, "intact", has_torch=(lighting_style == "standard" and not is_astral)))

    elif layout_id == "split_lane_ruin":
        # 1-2 toppled pillars cutting across the room + 1-2 intact or broken stumps
        cands = [
            (px, pz)
            for px, pz in corner_grid
            if _is_clear_of_doors(px, pz, hx, hz, doors, clearance=3.0) and _clear_of_focals(px, pz)
        ]
        rng.shuffle(cands)
        n_topple = min(len(cands), 2 if rng.random() < 0.55 else 1)
        for i, (px, pz) in enumerate(cands):
            if i < n_topple:
                tp = _try_topple_pillar(px, pz, hx, hz, doors, pillars, focal_features, rng)
                pillars.append(tp)
            elif i == n_topple and rng.random() < 0.45:
                pillars.append(PillarSpec(px, pz, "stump", has_torch=False))
            else:
                lit_torch = (not is_astral) and lighting_style == "ruined_dim" and (i % 2 == 0)
                pillars.append(PillarSpec(px, pz, "intact", has_torch=lit_torch))

    elif layout_id == "shattered_stumps":
        # 2-4 jagged broken stumps (or 1 surviving intact column)
        cands = [
            (px, pz)
            for px, pz in corner_grid
            if _is_clear_of_doors(px, pz, hx, hz, doors, clearance=3.0) and _clear_of_focals(px, pz)
        ]
        rng.shuffle(cands)
        keep_n = max(2, len(cands) - (1 if rng.random() < 0.35 else 0))
        for i, (px, pz) in enumerate(cands[:keep_n]):
            if i == 0 and rng.random() < 0.35:
                pillars.append(PillarSpec(px, pz, "intact", has_torch=(not is_astral and lighting_style == "ruined_dim")))
            else:
                pillars.append(PillarSpec(px, pz, "stump", has_torch=False))

    elif layout_id == "colonnade_nave":
        # Twin rows of 2-3 columns flanking a central aisle aligned with the primary door axis
        ew_axis = (("E" in doors or "W" in doors) and not ("N" in doors and "S" in doors)) or (hx > hz + 1.2)
        if ew_axis:
            lane_z = round(min(3.5, hz - 3.6), 2)
            xs = (-min(5.2, hx - 3.4), 0.0, min(5.2, hx - 3.4)) if hx >= 9.6 else (-min(4.2, hx - 3.2), min(4.2, hx - 3.2))
            raw_pts = [(round(x, 2), z) for x in xs for z in (-lane_z, lane_z)]
        else:
            lane_x = round(min(3.5, hx - 3.6), 2)
            zs = (-min(5.2, hz - 3.4), 0.0, min(5.2, hz - 3.4)) if hz >= 9.6 else (-min(4.2, hz - 3.2), min(4.2, hz - 3.2))
            raw_pts = [(x, round(z, 2)) for z in zs for x in (-lane_x, lane_x)]
        torch_budget = 4 if (lighting_style == "standard" and not is_astral) else 0
        for idx, (px, pz) in enumerate(raw_pts):
            if _is_clear_of_doors(px, pz, hx, hz, doors, clearance=2.8) and _clear_of_focals(px, pz):
                # Cap pillar torches at 4 (alternating on 6-pillar naves)
                give_torch = torch_budget > 0 and (len(raw_pts) <= 4 or idx % 2 == 0)
                if give_torch:
                    torch_budget -= 1
                pillars.append(PillarSpec(px, pz, "intact", has_torch=give_torch))

    elif layout_id == "rotunda_ring":
        # 6 columns arranged in an elliptical/circular perimeter ring
        rx = round(min(hx - 2.9, 6.2), 2)
        rz = round(min(hz - 2.9, 6.2), 2)
        angle_offset = 30.0 if ("N" in doors or "S" in doors) else 0.0
        torch_budget = 4 if (lighting_style == "standard" and not is_astral) else 0
        for i in range(6):
            ang = math.radians(angle_offset + i * 60.0)
            px = round(math.sin(ang) * rx, 2)
            pz = round(math.cos(ang) * rz, 2)
            if _is_clear_of_doors(px, pz, hx, hz, doors, clearance=2.8) and _clear_of_focals(px, pz):
                give_torch = torch_budget > 0 and (i % 2 == 0)
                if give_torch:
                    torch_budget -= 1
                pillars.append(PillarSpec(px, pz, "intact", has_torch=give_torch))

    elif layout_id == "twin_flanks":
        # 0 or 2 subtle corner pillars on one side so the twin features own the room
        if rng.random() < 0.65:
            side_pts = corner_grid[:2] if rng.random() < 0.5 else corner_grid[2:]
            for px, pz in side_pts:
                if _is_clear_of_doors(px, pz, hx, hz, doors, clearance=3.0) and _clear_of_focals(px, pz):
                    pillars.append(PillarSpec(px, pz, "intact", has_torch=(lighting_style == "standard" and not is_astral)))

    elif layout_id == "canal_bridge":
        # Standing or broken corner pillars on the dry banks flanking the canal
        for i, (px, pz) in enumerate(corner_grid):
            _fy, in_w = sample_floor_zones(px, pz, floor_zones)
            if in_w or not _is_clear_of_doors(px, pz, hx, hz, doors, clearance=3.0) or not _clear_of_focals(px, pz):
                continue
            state = "stump" if (i == 0 and rng.random() < 0.35) else "intact"
            pillars.append(PillarSpec(px, pz, state, has_torch=(state == "intact" and lighting_style == "standard" and not is_astral)))

    elif layout_id == "sunken_arena":
        # 4 corner columns perched cleanly on the outer walkway rim, leaving the sunken pit wide open
        rim_x = round(hx - 2.1, 2)
        rim_z = round(hz - 2.1, 2)
        for px, pz in ((-rim_x, -rim_z), (rim_x, -rim_z), (-rim_x, rim_z), (rim_x, rim_z)):
            if _is_clear_of_doors(px, pz, hx, hz, doors, clearance=2.8):
                pillars.append(PillarSpec(px, pz, "intact", has_torch=(lighting_style == "standard" and not is_astral)))

    elif layout_id == "split_terrace":
        # 2 flanking columns on the lower floor framing the terrace stairs
        lower_pts = []
        if terrace_wall == "N":
            lower_pts = [(-px_off, -pz_off), (px_off, -pz_off)]
        elif terrace_wall == "S":
            lower_pts = [(-px_off, pz_off), (px_off, pz_off)]
        elif terrace_wall == "E":
            lower_pts = [(-px_off, -pz_off), (-px_off, pz_off)]
        elif terrace_wall == "W":
            lower_pts = [(px_off, -pz_off), (px_off, pz_off)]
        for px, pz in lower_pts:
            if _is_clear_of_doors(px, pz, hx, hz, doors, clearance=3.0) and _clear_of_focals(px, pz):
                pillars.append(PillarSpec(px, pz, "intact", has_torch=(lighting_style == "standard" and not is_astral)))

    # Build braziers & wall sconces (E: keep total live flames <= 6 per room)
    braziers_out: list[tuple[float, float]] = []
    wall_sconces: tuple[WallSconceSpec, ...] = ()

    def _brazier_clear(bx: float, bz: float) -> bool:
        if not _is_clear_of_doors(bx, bz, hx, hz, doors, clearance=2.9):
            return False
        _fy, in_w = sample_floor_zones(bx, bz, floor_zones)
        if in_w:
            return False
        for zn in floor_zones:
            if zn.kind in ("stairs", "water_channel", "bridge") and zn.min_x - 0.5 <= bx <= zn.max_x + 0.5 and zn.min_z - 0.5 <= bz <= zn.max_z + 0.5:
                return False
        cols = collect_layout_colliders(pillars, braziers_out, focal_features)
        for ox, oz, r in cols:
            if (bx - ox) ** 2 + (bz - oz) ** 2 < (r + 1.05) ** 2:
                return False
        for ff in focal_features:
            if ff.kind == "oasis_pool":
                if (bx - ff.x) ** 2 + (bz - ff.z) ** 2 < (2.8 * ff.scale) ** 2:
                    return False
        return True

    if not is_astral:
        bx_off = round(min(3.4, hx - 5.2), 2)
        bz_off = round(min(3.4, hz - 5.2), 2)
        diag_cands = [(-bx_off, -bz_off), (bx_off, bz_off)] if room_id % 2 == 0 else [(-bx_off, bz_off), (bx_off, -bz_off)]

        if lighting_style == "standard":
            for bx, bz in diag_cands:
                if _brazier_clear(bx, bz):
                    braziers_out.append((bx, bz))
        elif lighting_style == "wall_sconces":
            wall_sconces = _build_wall_sconces(hx, hz, doors, max_sconces=4, rng=rng, lit=True)
        elif lighting_style == "single_hearth":
            # One focal hearth brazier in the center if free, else offset beside center
            for bx, bz in ((0.0, 0.0), (0.0, 2.2), (2.2, 0.0), (-2.2, 0.0)):
                if _brazier_clear(bx, bz):
                    braziers_out.append((bx, bz))
                    break
            wall_sconces = _build_wall_sconces(hx, hz, doors, max_sconces=2, rng=rng, lit=True)
        elif lighting_style == "ruined_dim":
            # At most 1 flickering brazier + 1-2 wall sconces
            for bx, bz in diag_cands[:1]:
                if _brazier_clear(bx, bz):
                    braziers_out.append((bx, bz))
            wall_sconces = _build_wall_sconces(hx, hz, doors, max_sconces=2, rng=rng, lit=True)
        elif lighting_style == "oculus_shaft":
            # Bright overhead shaft, minimal floor fire
            wall_sconces = _build_wall_sconces(hx, hz, doors, max_sconces=2, rng=rng, lit=True)

    # Final reachability safety net: if anything unexpected blocked a door path, drop toppled shafts to stumps
    final_cols = collect_layout_colliders(pillars, braziers_out, focal_features)
    if not verify_doors_connected(hx, hz, doors, final_cols):
        pillars = [
            PillarSpec(p.x, p.z, "stump", has_torch=False) if p.state == "toppled" else p
            for p in pillars
        ]
        final_cols = collect_layout_colliders(pillars, braziers_out, focal_features)
        if not verify_doors_connected(hx, hz, doors, final_cols):
            braziers_out = []

    # Build layout-aware tactical monster spawn slots & support/chest alcove slot
    def _slot_valid(sx: float, sz: float, existing: list[tuple[float, float]]) -> bool:
        if abs(sx) > hx - 1.5 or abs(sz) > hz - 1.5:
            return False
        if not _is_clear_of_doors(sx, sz, hx, hz, doors, clearance=2.9):
            return False
        for ox, oz, r in final_cols:
            if (sx - ox) ** 2 + (sz - oz) ** 2 < (r + 0.95) ** 2:
                return False
        for ex, ez in existing:
            if (sx - ex) ** 2 + (sz - ez) ** 2 < 2.2 * 2.2:
                return False
        return True

    raw_spawns: list[tuple[float, float]] = []
    support_cands: list[tuple[float, float]] = []

    if layout_id == "split_lane_ruin":
        # Place cover slots behind toppled shafts (perpendicular to each fallen pillar)
        for p in pillars:
            if p.state == "toppled":
                rad = math.radians(p.fall_deg)
                dx, dz = math.sin(rad), math.cos(rad)
                mid_x = p.x + dx * (1.25 + p.fall_len * 0.5)
                mid_z = p.z + dz * (1.25 + p.fall_len * 0.5)
                raw_spawns.append((round(mid_x - dz * 1.9, 2), round(mid_z + dx * 1.9, 2)))
                raw_spawns.append((round(mid_x + dz * 1.9, 2), round(mid_z - dx * 1.9, 2)))
    elif layout_id == "colonnade_nave":
        # Side-aisle ambush slots between colonnade and outer walls
        raw_spawns.extend([
            (round(-hx + 2.2, 2), round(hz * 0.30, 2)),
            (round(hx - 2.2, 2), round(-hz * 0.30, 2)),
            (round(-hx + 2.2, 2), round(-hz * 0.30, 2)),
            (round(hx - 2.2, 2), round(hz * 0.30, 2)),
        ])
        if focal_features:
            ff0 = focal_features[0]
            support_cands.append((round(ff0.x * 0.6, 2), round(ff0.z * 0.6, 2)))
    elif layout_id == "canal_bridge":
        # Opposing dry banks flanking the canal
        if canal_ew:
            raw_spawns.extend([
                (round(-hx * 0.42, 2), round(hz * 0.48, 2)),
                (round(hx * 0.42, 2), round(hz * 0.48, 2)),
                (round(-hx * 0.42, 2), round(-hz * 0.48, 2)),
                (round(hx * 0.42, 2), round(-hz * 0.48, 2)),
            ])
        else:
            raw_spawns.extend([
                (round(-hx * 0.48, 2), round(hz * 0.42, 2)),
                (round(-hx * 0.48, 2), round(-hz * 0.42, 2)),
                (round(hx * 0.48, 2), round(hz * 0.42, 2)),
                (round(hx * 0.48, 2), round(-hz * 0.42, 2)),
            ])
    elif layout_id == "sunken_arena":
        # Brawlers inside the sunken pit + flankers on the outer rim
        raw_spawns.extend([
            (-2.4, 2.2),
            (2.4, -2.2),
            (2.2, 2.4),
            (-2.2, -2.4),
        ])
        support_cands.extend([
            (round(-hx + 2.2, 2), 0.0),
            (round(hx - 2.2, 2), 0.0),
        ])
    elif layout_id == "split_terrace" and terrace_wall is not None:
        # Upper terrace defenders + lower floor guards
        if terrace_wall == "N":
            raw_spawns.extend([(-3.4, round(hz * 0.56, 2)), (3.4, round(hz * 0.56, 2)), (-3.6, round(-hz * 0.32, 2)), (3.6, round(-hz * 0.32, 2))])
            support_cands.append((0.0, round(hz * 0.38, 2)))
        elif terrace_wall == "S":
            raw_spawns.extend([(-3.4, round(-hz * 0.56, 2)), (3.4, round(-hz * 0.56, 2)), (-3.6, round(hz * 0.32, 2)), (3.6, round(hz * 0.32, 2))])
            support_cands.append((0.0, round(-hz * 0.38, 2)))
        elif terrace_wall == "E":
            raw_spawns.extend([(round(hx * 0.56, 2), -3.4), (round(hx * 0.56, 2), 3.4), (round(-hx * 0.32, 2), -3.6), (round(-hx * 0.32, 2), 3.6)])
            support_cands.append((round(hx * 0.38, 2), 0.0))
        else:
            raw_spawns.extend([(round(-hx * 0.56, 2), -3.4), (round(-hx * 0.56, 2), 3.4), (round(hx * 0.32, 2), -3.6), (round(hx * 0.32, 2), 3.6)])
            support_cands.append((round(-hx * 0.38, 2), 0.0))

    # Pad with classic quadrant fallbacks so every room always has >= 4 valid spawn slots
    raw_spawns.extend([
        (round(-hx * 0.42, 2), round(hz * 0.36, 2)),
        (round(hx * 0.42, 2), round(-hz * 0.36, 2)),
        (round(hx * 0.36, 2), round(hz * 0.40, 2)),
        (round(-hx * 0.36, 2), round(-hz * 0.40, 2)),
        (round(-hx * 0.25, 2), 0.0),
        (round(hx * 0.25, 2), 0.0),
    ])

    valid_spawns: list[tuple[float, float]] = []
    for sx, sz in raw_spawns:
        if _slot_valid(sx, sz, valid_spawns):
            valid_spawns.append((sx, sz))
            if len(valid_spawns) >= 5:
                break
    support_slot: tuple[float, float] | None = None
    for sx, sz in support_cands:
        if _slot_valid(sx, sz, []):
            support_slot = (sx, sz)
            break

    # Build doorless-wall architectural features (#2, batched into cutaway walls)
    wall_features = _build_wall_features(theme, doors, rng, max_features=2)

    # Build at most one lightweight event-driven interactive prop per room (#1, [F]-only, 0 per-frame cost)
    interactives: list[RoomInteractiveSpec] = []
    camp_ff = next((ff for ff in focal_features if ff.kind == "explorer_camp"), None)
    if camp_ff is not None:
        interactives.append(RoomInteractiveSpec("camp_journal", camp_ff.x, camp_ff.z, "Read Explorer's Journal"))
    elif lighting_style == "ruined_dim" and not is_astral:
        spot = support_slot or (valid_spawns[0] if valid_spawns else None)
        if spot is not None and _is_clear_of_doors(spot[0], spot[1], hx, hz, doors, clearance=2.8):
            interactives.append(RoomInteractiveSpec("cold_shrine", spot[0], spot[1], "Light Cold Shrine"))
    elif layout_id in ("split_terrace", "canal_bridge") and rng.random() < 0.55:
        spot = support_slot or (valid_spawns[0] if valid_spawns else None)
        if spot is not None and _is_clear_of_doors(spot[0], spot[1], hx, hz, doors, clearance=2.8):
            interactives.append(RoomInteractiveSpec("alcove_lever", spot[0], spot[1], "Pull Stone Lever"))

    return RoomLayoutResult(
        layout_id=layout_id,
        pillars=tuple(pillars),
        braziers=tuple(braziers_out),
        wall_sconces=wall_sconces,
        focal_features=tuple(focal_features),
        lighting_style=lighting_style,
        light_mult=LIGHTING_INTENSITY.get(lighting_style, 1.0),
        floor_zones=tuple(floor_zones),
        spawn_slots=tuple(valid_spawns),
        support_slot=support_slot,
        wall_features=wall_features,
        shape_profile=shape_profile,
        interactives=tuple(interactives),
    )
