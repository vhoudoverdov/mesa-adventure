"""Handcrafted 3D Ursina visuals for Frontier Outposts & Contested Roads.

Builds 5 richly textured architectural stages (`raider_camp`, `bivouac`, `waystation`,
`thriving_post`, `sacked`) plus 6 bespoke Guild-Signature trade workshops and 3D heraldic
emblems from pure `BoxSpec` tuples:
  - Running-bond staggered ashlar masonry with recessed mortar cores, bossed relief stones,
    and tooth-interlocked corner quoins (`texture-surfaces`)
  - Overlapping multi-course shingled/slate gable roofs obeying `construct-buildings` rotation laws
  - Zero same-normal coplanar faces (`eps = 0.0059` verified across all `5 stages x 6 guilds`)
  - Batched into 1 static lit GeomNode per site via `world/mesh_utils.py`, zero `PointLight`s,
    rebuilt only on state transitions, and distance-culled at 10 Hz.
"""
from __future__ import annotations

import math
import zlib
from typing import Any, Callable, Mapping, Sequence

from core.fort_works import PlotView
from core.frontier_outposts_site import (
    OUTPOST_SITES,
    GATE_HALF_W,
    SIDE_GATE_HALF_W,
    SIDE_GATE_Z,
    WALL_NORTH_Z,
    WALL_SOUTH_Z,
    FortEnclosure,
    OutpostSiteSpec,
    WallRun,
    fort_enclosure,
    local_to_world,
)
from core.guilds import GUILD_BY_ID

# Pure box spec: (pos, scale, rgb, rot_xyz, emissive, fx_tag)
BoxSpec = tuple[
    tuple[float, float, float],
    tuple[float, float, float],
    tuple[int, int, int],
    tuple[float, float, float],
    bool,
    str,
]

# --- Architectural & Prop Palettes -------------------------------------------------------------------------
MORTAR_DARK = (58, 58, 64)
STONE_BASE = (108, 112, 120)
STONE_CURB = (128, 132, 140)
STONE_QUOIN = (138, 142, 150)
STONE_CHAR = (50, 48, 52)
SOOT_BLACK = (34, 32, 36)
ASH_GREY = (74, 72, 78)

TIMBER_DARK = (74, 48, 30)
TIMBER_MID = (112, 72, 44)
TIMBER_WARM = (144, 96, 56)
TIMBER_PALE = (172, 126, 78)
TIMBER_CHAR = (42, 34, 30)

SHINGLE_SUB = (56, 38, 28)
SHINGLE_BASE = (92, 58, 42)
SLATE_SUB = (46, 52, 62)
SLATE_BASE = (74, 84, 98)

CANVAS_CREAM = (218, 204, 174)
CANVAS_TAN = (188, 168, 134)
CANVAS_SHADOW = (154, 136, 106)
ROPE_HEMP = (178, 152, 104)
PARCHMENT = (234, 220, 184)
WAX_SEAL = (174, 42, 44)

IRON_DARK = (46, 48, 56)
IRON_MID = (74, 78, 88)
STEEL_BRIGHT = (164, 172, 184)
BRASS = (198, 154, 68)
BRASS_GOLD = (234, 192, 88)
COPPER_ORE = (178, 104, 64)
AMETHYST_ORE = (156, 92, 208)

BONE_PALE = (222, 212, 190)
BONE_AGED = (186, 174, 148)
RAIDER_CRIMSON = (146, 32, 34)
RAIDER_TATTER = (104, 24, 28)
LEATHER_BROWN = (124, 74, 42)
WICKER = (164, 126, 76)

EMBER_BED = (238, 88, 28)
FLAME_OUTER = (255, 134, 36)
FLAME_CORE = (255, 218, 92)
LANTERN_GLOW = (255, 214, 118)
SMOKE_DARK = (62, 60, 66)

DEFAULT_GUILD_RGB: tuple[int, int, int] = (116, 92, 58)


def _crc(text: str) -> int:
    return zlib.crc32(text.encode("utf-8")) & 0xFFFFFFFF


def _clamp_rgb(rgb: tuple[int, int, int], delta: int) -> tuple[int, int, int]:
    return (
        max(16, min(248, int(rgb[0]) + delta)),
        max(16, min(248, int(rgb[1]) + delta)),
        max(16, min(248, int(rgb[2]) + delta)),
    )


def _four_tones(base: tuple[int, int, int]) -> tuple[tuple[int, int, int], ...]:
    return (
        base,
        _clamp_rgb(base, 13),
        _clamp_rgb(base, -12),
        _clamp_rgb(base, 6),
    )


def _guild_palette(guild_id: str) -> tuple[tuple[int, int, int], tuple[int, int, int], tuple[int, int, int]]:
    """Return `(primary_rgb, trim_rgb, dark_rgb)` for `guild_id`."""
    spec = GUILD_BY_ID.get(guild_id)
    base = spec.rgb if spec is not None else DEFAULT_GUILD_RGB
    bright = _clamp_rgb(base, 36)
    trim = BRASS_GOLD if guild_id in ("wayfarers", "deepdelvers", "greenhand") else (
        (194, 224, 242) if guild_id in ("tidecallers", "lanternreed") else (214, 218, 228)
    )
    dark = _clamp_rgb(base, -26)
    return bright, trim, dark


def _spec(
    pos: tuple[float, float, float],
    scale: tuple[float, float, float],
    rgb: tuple[int, int, int],
    rot: tuple[float, float, float] = (0.0, 0.0, 0.0),
    emissive: bool = False,
    fx_tag: str = "",
) -> BoxSpec:
    return (pos, scale, rgb, rot, emissive, fx_tag)


# --- Reusable Textured Surface Helpers (`texture-surfaces` & `construct-buildings`) ------------------------
def _emit_flagstone_pad(
    boxes: list[BoxSpec],
    *,
    cx: float,
    cz: float,
    width: float,
    depth: float,
    top_y: float = 0.14,
    sunk_bottom_y: float = -0.38,
    base_rgb: tuple[int, int, int] = STONE_BASE,
    curb_rgb: tuple[int, int, int] = STONE_CURB,
    mortar_rgb: tuple[int, int, int] = MORTAR_DARK,
    rows: int = 3,
    cols: int = 4,
    seed_tag: str = "pad",
) -> None:
    """Sunk foundation plinth + recessed mortar bed + staggered running-bond flagstones + proud corner piers."""
    h_core = top_y - sunk_bottom_y
    cy_core = 0.5 * (top_y + sunk_bottom_y)
    # Recessed mortar core (`y_top = top_y`)
    boxes.append(_spec((cx, cy_core, cz), (width, h_core, depth), mortar_rgb))

    # Four proud corner curb piers (`+0.028u` proud horizontally, top at `top_y + 0.036`)
    pier = 0.24
    proud = 0.028
    p_top = top_y + 0.036
    ph = p_top - (sunk_bottom_y + 0.04)
    pcy = 0.5 * (p_top + sunk_bottom_y + 0.04)
    for sx in (-1.0, 1.0):
        for sz in (-1.0, 1.0):
            px = cx + sx * (width * 0.5 - pier * 0.5 + proud)
            pz = cz + sz * (depth * 0.5 - pier * 0.5 + proud)
            boxes.append(_spec((px, pcy, pz), (pier, ph, pier), curb_rgb))

    # Staggered running-bond interior flagstones (`top_y + 0.022` / `+ 0.032` bossed)
    tones = _four_tones(base_rgb)
    in_w = width - 2 * pier - 0.06
    in_d = depth - 2 * pier - 0.06
    if in_w <= 0.3 or in_d <= 0.3:
        return
    gap = 0.030
    row_d = (in_d - gap * (rows - 1)) / rows
    z0 = cz - in_d * 0.5
    x0 = cx - in_w * 0.5
    for r in range(rows):
        rz = z0 + r * (row_d + gap) + row_d * 0.5
        weights = [1.0] * cols if (r % 2 == 0) else ([0.5] + [1.0] * (cols - 1) + [0.5])
        denom = float(cols)
        avail_w = in_w - gap * (len(weights) - 1)
        cur_x = x0
        prev_sh = -1
        for c_idx, w in enumerate(weights):
            tw = avail_w * (w / denom)
            tx = cur_x + tw * 0.5
            cur_x += tw + gap
            h_val = _crc(f"{seed_tag}|{r}|{c_idx}")
            sh = h_val % 4
            if c_idx > 0 and sh == prev_sh:
                sh = (sh + 1) % 4
            prev_sh = sh
            bossed = (h_val >> 3) % 5 == 0
            th = 0.044 if bossed else 0.034
            ty = top_y + (0.032 if bossed else 0.022) - th * 0.5
            boxes.append(_spec((tx, ty, rz), (tw, th, row_d), tones[sh]))


def _emit_ashlar_wall_z(
    boxes: list[BoxSpec],
    *,
    cx: float,
    z_outer: float,
    normal_sign: float,
    width: float,
    y0: float,
    y1: float,
    rows: int = 3,
    cols: int = 3,
    base_rgb: tuple[int, int, int] = STONE_BASE,
    inset_even: float = 0.28,
    inset_odd: float = 0.18,
    seed_tag: str = "wallz",
) -> None:
    """Dress an exposed `+Z` (`normal_sign=+1`) or `-Z` (`normal_sign=-1`) masonry face with running-bond ashlar."""
    tones = _four_tones(base_rgb)
    gap = 0.028
    tot_h = y1 - y0 - 0.06
    if tot_h <= 0.25:
        return
    rh = (tot_h - gap * (rows - 1)) / rows
    for r in range(rows):
        ry = y0 + 0.03 + r * (rh + gap) + rh * 0.5
        inset = inset_even if (r % 2 == 0) else inset_odd
        span = width - 2.0 * inset
        if span <= 0.25:
            continue
        weights = [1.0] * cols if (r % 2 == 0) else ([0.5] + [1.0] * (cols - 1) + [0.5])
        avail = span - gap * (len(weights) - 1)
        cur_x = cx - span * 0.5
        prev_sh = -1
        for c_idx, w in enumerate(weights):
            bw = avail * (w / float(cols))
            bx = cur_x + bw * 0.5
            cur_x += bw + gap
            hv = _crc(f"{seed_tag}|{r}|{c_idx}")
            sh = hv % 4
            if c_idx > 0 and sh == prev_sh:
                sh = (sh + 1) % 4
            prev_sh = sh
            bossed = (hv >> 4) % 4 == 0
            d_out = 0.034 if bossed else 0.022
            d_in = 0.014
            sz = d_in + d_out
            bz = z_outer + normal_sign * (d_out - sz * 0.5)
            boxes.append(_spec((bx, ry, bz), (bw, rh, sz), tones[sh]))


def _emit_ashlar_wall_x(
    boxes: list[BoxSpec],
    *,
    x_outer: float,
    cz: float,
    normal_sign: float,
    depth: float,
    y0: float,
    y1: float,
    rows: int = 3,
    cols: int = 3,
    base_rgb: tuple[int, int, int] = STONE_BASE,
    inset_even: float = 0.18,
    inset_odd: float = 0.28,
    seed_tag: str = "wallx",
) -> None:
    """Dress an exposed `+X` (`normal_sign=+1`) or `-X` (`normal_sign=-1`) masonry face with running-bond ashlar."""
    tones = _four_tones(base_rgb)
    gap = 0.028
    tot_h = y1 - y0 - 0.06
    if tot_h <= 0.25:
        return
    rh = (tot_h - gap * (rows - 1)) / rows
    for r in range(rows):
        ry = y0 + 0.03 + r * (rh + gap) + rh * 0.5
        inset = inset_even if (r % 2 == 0) else inset_odd
        span = depth - 2.0 * inset
        if span <= 0.25:
            continue
        weights = [1.0] * cols if (r % 2 == 0) else ([0.5] + [1.0] * (cols - 1) + [0.5])
        avail = span - gap * (len(weights) - 1)
        cur_z = cz - span * 0.5
        prev_sh = -1
        for c_idx, w in enumerate(weights):
            bd = avail * (w / float(cols))
            bz = cur_z + bd * 0.5
            cur_z += bd + gap
            hv = _crc(f"{seed_tag}|{r}|{c_idx}")
            sh = hv % 4
            if c_idx > 0 and sh == prev_sh:
                sh = (sh + 1) % 4
            prev_sh = sh
            bossed = (hv >> 4) % 4 == 0
            d_out = 0.034 if bossed else 0.022
            d_in = 0.014
            sx = d_in + d_out
            bx = x_outer + normal_sign * (d_out - sx * 0.5)
            boxes.append(_spec((bx, ry, bz), (sx, rh, bd), tones[sh]))


def _emit_corner_quoins(
    boxes: list[BoxSpec],
    *,
    cx: float,
    cz: float,
    width: float,
    depth: float,
    y0: float,
    y1: float,
    rows: int = 3,
    quoin_rgb: tuple[int, int, int] = STONE_QUOIN,
    corners: tuple[tuple[int, int], ...] = ((-1, -1), (1, -1), (-1, 1), (1, 1)),
) -> None:
    """Single-box tooth-interlocked 90° corner quoins (`+0.048u` proud; zero crossing `±Y` overlaps)."""
    gap = 0.028
    tot_h = y1 - y0 - 0.06
    if tot_h <= 0.25:
        return
    rh = (tot_h - gap * (rows - 1)) / rows
    proud = 0.048
    arm_long = 0.24
    arm_short = 0.14
    tones = (quoin_rgb, _clamp_rgb(quoin_rgb, -10))
    if width <= 0.45:
        # Thin Z-oriented masonry wing wall: emit 1 full-width end quoin per Z end so left/right quoins never overlap
        sx_full = width + 2.0 * proud
        for r in range(rows):
            ry = y0 + 0.03 + r * (rh + gap) + rh * 0.5
            reach_z = arm_short if (r % 2 == 0) else arm_long
            sz = reach_z + proud
            rgb = tones[r % 2]
            for sgn_z in sorted({c[1] for c in corners}):
                qz = cz + sgn_z * (depth * 0.5 + proud - sz * 0.5)
                boxes.append(_spec((cx, ry, qz), (sx_full, rh, sz), rgb))
        return
    if depth <= 0.45:
        # Thin freestanding masonry wall: emit 1 full-depth end quoin per side so front/back quoins never overlap
        sz_full = depth + 2.0 * proud
        for r in range(rows):
            ry = y0 + 0.03 + r * (rh + gap) + rh * 0.5
            reach_x = arm_long if (r % 2 == 0) else arm_short
            sx = reach_x + proud
            rgb = tones[r % 2]
            for sgn_x in sorted({c[0] for c in corners}):
                qx = cx + sgn_x * (width * 0.5 + proud - sx * 0.5)
                boxes.append(_spec((qx, ry, cz), (sx, rh, sz_full), rgb))
        return
    for r in range(rows):
        ry = y0 + 0.03 + r * (rh + gap) + rh * 0.5
        reach_x = arm_long if (r % 2 == 0) else arm_short
        reach_z = arm_short if (r % 2 == 0) else arm_long
        sx = reach_x + proud
        sz = reach_z + proud
        rgb = tones[r % 2]
        for sgn_x, sgn_z in corners:
            qx = cx + sgn_x * (width * 0.5 + proud - sx * 0.5)
            qz = cz + sgn_z * (depth * 0.5 + proud - sz * 0.5)
            boxes.append(_spec((qx, ry, qz), (sx, rh, sz), rgb))


def _emit_shingled_gable_roof(
    boxes: list[BoxSpec],
    *,
    cx: float,
    cz: float,
    eave_y: float,
    span_x: float,
    half_span_z: float,
    pitch_deg: float = 25.0,
    sub_rgb: tuple[int, int, int] = SHINGLE_SUB,
    tile_rgb: tuple[int, int, int] = SHINGLE_BASE,
    ridge_rgb: tuple[int, int, int] = TIMBER_DARK,
    courses: int = 3,
    cols: int = 4,
    seed_tag: str = "roof",
) -> float:
    """Pitched X-ridge gable roof with sub-deck, stepped overlapping shingle courses & ridge beam.

    Obeys `construct-buildings`: `-Z` slope uses `rot_x = -pitch_deg`, `+Z` slope uses `rot_x = +pitch_deg`.
    Returns world `apex_y`.
    """
    rad = math.radians(pitch_deg)
    cos_p = math.cos(rad)
    sin_p = math.sin(rad)
    slope_len = half_span_z / cos_p
    apex_y = eave_y + half_span_z * math.tan(rad)
    mid_y = eave_y + 0.5 * half_span_z * math.tan(rad)
    sub_t = 0.08

    tones = _four_tones(tile_rgb)
    for sgn_z in (-1.0, 1.0):
        rot_x = sgn_z * pitch_deg
        # Sub-roof deck (slight 0.03u width step on +Z half so meeting sub-decks never share ±X planes at ridge)
        sub_cz = cz + sgn_z * (half_span_z * 0.5)
        sub_w = span_x if sgn_z < 0 else (span_x - 0.030)
        boxes.append(_spec((cx, mid_y, sub_cz), (sub_w, sub_t, slope_len), sub_rgb, rot=(rot_x, 0.0, 0.0)))

        # Outward normal of tilted slab (`-Z` half leans toward `-Z,+Y`; `+Z` half leans toward `+Z,+Y`)
        ny = cos_p
        nz = sgn_z * sin_p
        course_len = slope_len / courses
        for r in range(courses):
            # Upper courses (`r` closer to ridge) step `+0.022u` prouder along normal so laps never co-plane!
            # `s_pos` runs from eave (`r=0`) up toward ridge (`r=courses-1`).
            s_frac = (r + 0.5) / courses  # 0 = eave, 1 = ridge
            dist_from_ridge = (1.0 - s_frac) * slope_len
            base_y = apex_y - dist_from_ridge * sin_p
            base_z = cz + sgn_z * (dist_from_ridge * cos_p)

            n_off = sub_t * 0.5 + 0.020 + r * 0.022
            tile_t = 0.028
            row_w = span_x - (0.04 if (r % 2 == 0) else 0.084)  # stagger gable ends by 0.022u per side!
            gap = 0.024
            weights = [1.0] * cols if (r % 2 == 0) else ([0.5] + [1.0] * (cols - 1) + [0.5])
            avail_w = row_w - gap * (len(weights) - 1)
            cur_x = cx - row_w * 0.5
            prev_sh = -1
            c_len = course_len * 0.94
            for c_idx, w in enumerate(weights):
                tw = avail_w * (w / float(cols))
                tx = cur_x + tw * 0.5
                cur_x += tw + gap
                hv = _crc(f"{seed_tag}|{int(sgn_z)}|{r}|{c_idx}")
                sh = hv % 4
                if c_idx > 0 and sh == prev_sh:
                    sh = (sh + 1) % 4
                prev_sh = sh
                ty = base_y + ny * n_off
                tz = base_z + nz * n_off
                boxes.append(_spec((tx, ty, tz), (tw, tile_t, c_len), tones[sh], rot=(rot_x, 0.0, 0.0)))

    # Proud ridge beam (`span_x + 0.14` so its `±X` ends clear every shingle course cleanly)
    ridge_y = apex_y + sub_t * 0.5 + 0.020 + courses * 0.022 + 0.055
    boxes.append(_spec((cx, ridge_y, cz), (span_x + 0.14, 0.13, 0.15), ridge_rgb))
    # Carved gable finials at both ridge tips
    for sgn_x in (-1.0, 1.0):
        fx = cx + sgn_x * (span_x * 0.5 + 0.04)
        boxes.append(_spec((fx, ridge_y + 0.125, cz), (0.09, 0.12, 0.09), BRASS))
    return apex_y


# --- Bespoke 3D Guild Heraldic Emblems & Charter Fixtures ---------------------------------------
def _emit_guild_emblem_z(
    boxes: list[BoxSpec],
    *,
    guild_id: str,
    cx: float,
    cy: float,
    z_face: float,
    normal_sign: float,
    trim_rgb: tuple[int, int, int],
    scale: float = 1.0,
) -> None:
    """Emit a proud, non-overlapping 3D guild crest on a `±Z` banner or charter plaque."""
    # Tier 1 (`+0.020u` off cloth/panel): primary emblem silhouette (`t1 = 0.022`)
    # Tier 2 (`+0.046u` off cloth/panel): crossing/gem foreground detail (`t2 = 0.022`)
    z1 = z_face + normal_sign * 0.020
    z2 = z_face + normal_sign * 0.046
    t = 0.022
    s = scale

    if guild_id == "deepdelvers":
        # Pickaxe shaft + curved pick head + glowing amethyst lantern core
        boxes.append(_spec((cx, cy - 0.02 * s, z1), (0.05 * s, 0.30 * s, t), TIMBER_PALE))
        boxes.append(_spec((cx, cy + 0.11 * s, z2), (0.28 * s, 0.06 * s, t), STEEL_BRIGHT))
        boxes.append(_spec((cx, cy - 0.10 * s, z2), (0.09 * s, 0.09 * s, t), AMETHYST_ORE, emissive=True))
    elif guild_id == "ironvein":
        # Horned blacksmith anvil + bright hot ingot bar above
        boxes.append(_spec((cx, cy - 0.11 * s, z1), (0.22 * s, 0.06 * s, t), IRON_DARK))
        boxes.append(_spec((cx, cy - 0.03 * s, z1), (0.12 * s, 0.08 * s, t), IRON_MID))
        boxes.append(_spec((cx + 0.02 * s, cy + 0.05 * s, z1), (0.28 * s, 0.07 * s, t), STEEL_BRIGHT))
        boxes.append(_spec((cx, cy + 0.14 * s, z2), (0.16 * s, 0.05 * s, t), BRASS_GOLD))
    elif guild_id == "tidecallers":
        # Three-pronged sea trident
        boxes.append(_spec((cx, cy - 0.05 * s, z1), (0.045 * s, 0.24 * s, t), trim_rgb))
        boxes.append(_spec((cx, cy + 0.05 * s, z2), (0.24 * s, 0.045 * s, t), trim_rgb))
        for ox in (-0.095, 0.0, 0.095):
            boxes.append(_spec((cx + ox * s, cy + 0.13 * s, z1), (0.04 * s, 0.10 * s, t), BRASS_GOLD))
    elif guild_id == "lanternreed":
        # Tall marsh reed stalk + side leaf + glowing lantern drop
        boxes.append(_spec((cx - 0.04 * s, cy, z1), (0.04 * s, 0.30 * s, t), trim_rgb))
        boxes.append(_spec((cx + 0.02 * s, cy + 0.12 * s, z2), (0.14 * s, 0.04 * s, t), trim_rgb))
        boxes.append(_spec((cx + 0.07 * s, cy + 0.02 * s, z2), (0.08 * s, 0.11 * s, t), LANTERN_GLOW, emissive=True))
    elif guild_id == "greenhand":
        # Three-leaf botanical sprig + golden seed crown
        boxes.append(_spec((cx, cy - 0.04 * s, z1), (0.045 * s, 0.24 * s, t), (156, 218, 124)))
        boxes.append(_spec((cx - 0.08 * s, cy + 0.02 * s, z2), (0.10 * s, 0.055 * s, t), (132, 204, 106)))
        boxes.append(_spec((cx + 0.08 * s, cy + 0.06 * s, z2), (0.10 * s, 0.055 * s, t), (132, 204, 106)))
        boxes.append(_spec((cx, cy + 0.13 * s, z2), (0.08 * s, 0.08 * s, t), BRASS_GOLD))
    else:  # "wayfarers" or fallback
        # Compass star / wagon hub emblem
        boxes.append(_spec((cx, cy, z1), (0.26 * s, 0.055 * s, t), trim_rgb))
        boxes.append(_spec((cx, cy, z2), (0.055 * s, 0.26 * s, t), trim_rgb))
        boxes.append(_spec((cx, cy, z2 + normal_sign * 0.022), (0.09 * s, 0.09 * s, t), BRASS_GOLD))


def _emit_guild_banner(
    boxes: list[BoxSpec],
    *,
    guild_id: str,
    px: float,
    pz: float,
    base_y: float,
    pole_h: float = 3.10,
    normal_sign: float = -1.0,
) -> None:
    """Tall freestanding timber-and-brass heraldic banner pole with cloth drape, trim & 3D guild crest."""
    primary_rgb, trim_rgb, dark_rgb = _guild_palette(guild_id)
    # Stone collar at base (`y in [base_y, base_y + 0.20]`); pole starts flush atop collar (`y >= base_y + 0.20`)
    boxes.append(_spec((px, base_y + 0.10, pz), (0.18, 0.20, 0.18), STONE_CURB))
    shaft_h = pole_h - 0.20
    boxes.append(_spec((px, base_y + 0.20 + shaft_h * 0.5, pz), (0.10, shaft_h, 0.10), TIMBER_DARK))
    top_y = base_y + pole_h
    boxes.append(_spec((px, top_y + 0.07, pz), (0.13, 0.14, 0.13), BRASS_GOLD))
    # Crossbar offset forward in `normal_sign` (`z_cloth`) so swaying banner cloth never intersects pole!
    z_bar = pz + normal_sign * 0.10
    bar_y = top_y - 0.18
    boxes.append(_spec((px, bar_y, z_bar), (0.78, 0.07, 0.07), TIMBER_WARM))
    for sx in (-1.0, 1.0):
        boxes.append(_spec((px + sx * 0.42, bar_y, z_bar), (0.06, 0.09, 0.09), BRASS))
    # Layered cloth banner (`z_cloth` cleanly clear of pole `pz ± 0.05`)
    cloth_h = 1.06
    cloth_cy = bar_y - 0.055 - cloth_h * 0.5
    boxes.append(_spec((px, cloth_cy, z_bar), (0.64, cloth_h, 0.036), primary_rgb))
    # Contrasting top header band & bottom swallowtail fringe tabs (stepped proud in `Z` & non-overlapping in `Y`)
    z_trim = z_bar + normal_sign * 0.032
    boxes.append(_spec((px, bar_y - 0.11, z_trim), (0.68, 0.08, 0.022), dark_rgb))
    for ox in (-0.21, 0.0, 0.21):
        boxes.append(_spec((px + ox, cloth_cy - cloth_h * 0.5 - 0.055, z_bar), (0.15, 0.11, 0.030), trim_rgb))
    # Bespoke 3D guild crest centered on banner front
    _emit_guild_emblem_z(
        boxes,
        guild_id=guild_id,
        cx=px,
        cy=cloth_cy + 0.02,
        z_face=z_bar + normal_sign * 0.018,
        normal_sign=normal_sign,
        trim_rgb=trim_rgb,
        scale=1.05,
    )


def _emit_charter_post(
    boxes: list[BoxSpec],
    *,
    cx: float,
    cz: float,
    guild_id: str = "",
    ornate: bool = False,
) -> None:
    """Frontier Charter Notice Post at `(cx, cz)` where players press `[F]` to inspect, bolster, or rest."""
    primary_rgb, trim_rgb, _ = _guild_palette(guild_id) if guild_id else (TIMBER_MID, BRASS, TIMBER_DARK)
    # Sunk stone base & sturdy upright post(s)
    boxes.append(_spec((cx, -0.08, cz), (0.86 if ornate else 0.64, 0.36, 0.56), STONE_CURB))
    if ornate:
        for sx in (-0.32, 0.32):
            boxes.append(_spec((cx + sx, 0.84, cz), (0.11, 1.48, 0.11), TIMBER_DARK))
        # Notice backing board (`z in [cz - 0.04, cz + 0.04]`, `x in [cx - 0.26, cx + 0.26]`)
        boxes.append(_spec((cx, 1.06, cz), (0.52, 0.66, 0.08), TIMBER_MID))
        # Pitched mini-shingle hood (`construct-buildings` sign law: `-Z` -> `-22°`, `+Z` -> `+22°`)
        boxes.append(_spec((cx, 1.62, cz), (0.94, 0.09, 0.14), TIMBER_DARK))
        boxes.append(_spec((cx, 1.68, cz - 0.17), (0.90, 0.06, 0.34), SHINGLE_BASE, rot=(-22.0, 0.0, 0.0)))
        boxes.append(_spec((cx, 1.68, cz + 0.17), (0.90, 0.06, 0.34), SHINGLE_BASE, rot=(22.0, 0.0, 0.0)))
        boxes.append(_spec((cx, 1.79, cz), (0.98, 0.08, 0.10), TIMBER_DARK))
        # Pinned parchment notice & wax seal on South (`-Z`) face (strictly stepped planes!)
        boxes.append(_spec((cx - 0.11, 1.04, cz - 0.056), (0.20, 0.30, 0.020), PARCHMENT))
        boxes.append(_spec((cx - 0.11, 0.94, cz - 0.078), (0.05, 0.05, 0.020), WAX_SEAL))
        # Guild emblem medallion on right half of board
        boxes.append(_spec((cx + 0.12, 1.08, cz - 0.056), (0.20, 0.24, 0.020), primary_rgb))
        if guild_id:
            _emit_guild_emblem_z(
                boxes, guild_id=guild_id, cx=cx + 0.12, cy=1.08, z_face=cz - 0.066, normal_sign=-1.0, trim_rgb=trim_rgb, scale=0.55
            )
        # Hanging brass charter lantern on East arm
        boxes.append(_spec((cx + 0.48, 1.46, cz), (0.20, 0.06, 0.06), IRON_DARK))
        boxes.append(_spec((cx + 0.55, 1.32, cz), (0.12, 0.16, 0.12), LANTERN_GLOW, emissive=True))
        boxes.append(_spec((cx + 0.55, 1.42, cz), (0.16, 0.04, 0.16), BRASS))
    else:
        boxes.append(_spec((cx, 0.78, cz), (0.12, 1.36, 0.12), TIMBER_DARK))
        boxes.append(_spec((cx, 1.12, cz - 0.09), (0.46, 0.42, 0.06), TIMBER_WARM))
        boxes.append(_spec((cx, 1.36, cz - 0.10), (0.54, 0.06, 0.14), TIMBER_DARK))
        boxes.append(_spec((cx - 0.07, 1.10, cz - 0.135), (0.22, 0.28, 0.020), PARCHMENT))
        boxes.append(_spec((cx - 0.07, 1.01, cz - 0.158), (0.05, 0.05, 0.020), WAX_SEAL))
        boxes.append(_spec((cx + 0.13, 1.14, cz - 0.135), (0.11, 0.16, 0.020), primary_rgb))


# --- Six Guild-Signature Trade Workshops (Stage 3 East Apron `(2.22, 0.62)`) -------------------------------
def _emit_guild_trade_workshop(boxes: list[BoxSpec], guild_id: str) -> None:
    """Build a distinctive, handcrafted guild workshop vignette on the East apron `(cx=2.22, cz=0.62)`."""
    cx, cz = 2.22, 0.62
    _emit_flagstone_pad(
        boxes, cx=cx, cz=cz, width=1.82, depth=2.12, top_y=0.12, rows=2, cols=2, seed_tag=f"ws_{guild_id}"
    )
    base_y = 0.142

    if guild_id == "deepdelvers":
        # Iron-strapped Mine-Rail Timber Tipple Cart heaped with glowing amethyst & gold ore geodes + pickaxe stand
        for rz in (-0.34, 0.34):
            boxes.append(_spec((cx, base_y + 0.03, cz + rz), (1.36, 0.06, 0.08), IRON_MID))
        # 4 flanged iron cart wheels (`z = cz ± 0.34`, outside chassis `z in [-0.28, +0.28]`)
        for wx in (-0.38, 0.38):
            for wz in (-0.36, 0.36):
                boxes.append(_spec((cx + wx, base_y + 0.18, cz + wz), (0.24, 0.24, 0.06), IRON_DARK))
                boxes.append(_spec((cx + wx, base_y + 0.18, cz + wz + (0.045 if wz > 0 else -0.045)), (0.08, 0.08, 0.03), BRASS))
        # Flared oak hopper tub (`y in [0.28, 0.84]`) with iron corner straps
        boxes.append(_spec((cx, base_y + 0.42, cz), (1.06, 0.52, 0.60), TIMBER_MID))
        boxes.append(_spec((cx, base_y + 0.71, cz), (1.16, 0.06, 0.68), IRON_DARK))
        # Heaped ore bed + sparkling amethyst & shiny gold geode clusters
        boxes.append(_spec((cx, base_y + 0.78, cz), (0.94, 0.08, 0.50), STONE_CHAR))
        boxes.append(_spec((cx - 0.22, base_y + 0.89, cz - 0.06), (0.22, 0.16, 0.20), AMETHYST_ORE, emissive=True))
        boxes.append(_spec((cx + 0.16, base_y + 0.88, cz + 0.08), (0.24, 0.14, 0.22), BRASS_GOLD))
        boxes.append(_spec((cx + 0.02, base_y + 0.94, cz - 0.10), (0.15, 0.18, 0.15), AMETHYST_ORE, emissive=True))
        # Side miner's tool rack (`cz + 0.74`) with upright brass Davy lamp (`sz = 0.11` proud of `0.08` shaft)
        boxes.append(_spec((cx - 0.42, base_y + 0.36, cz + 0.74), (0.08, 0.72, 0.08), TIMBER_WARM))
        boxes.append(_spec((cx - 0.42, base_y + 0.74, cz + 0.74), (0.36, 0.07, 0.11), STEEL_BRIGHT))
        boxes.append(_spec((cx + 0.44, base_y + 0.16, cz + 0.72), (0.16, 0.32, 0.16), LANTERN_GLOW, emissive=True))
        boxes.append(_spec((cx + 0.44, base_y + 0.35, cz + 0.72), (0.20, 0.06, 0.20), BRASS))

    elif guild_id == "ironvein":
        # Heavy Horned Blacksmith Anvil on Oak Stump + Quench Barrel + Stacked Bronze/Steel Ingot Rack
        ax, az = cx - 0.20, cz - 0.22
        boxes.append(_spec((ax, base_y + 0.24, az), (0.56, 0.48, 0.56), TIMBER_DARK))
        boxes.append(_spec((ax, base_y + 0.51, az), (0.62, 0.06, 0.62), IRON_DARK))
        boxes.append(_spec((ax, base_y + 0.63, az), (0.44, 0.18, 0.30), IRON_MID))
        boxes.append(_spec((ax, base_y + 0.79, az), (0.68, 0.14, 0.34), STEEL_BRIGHT))
        boxes.append(_spec((ax - 0.45, base_y + 0.80, az), (0.22, 0.10, 0.20), IRON_MID))  # anvil horn
        # Glowing hot bar & blacksmith hammer resting on anvil face (`handle centered vertically in hammer head`)
        boxes.append(_spec((ax + 0.06, base_y + 0.885, az - 0.05), (0.32, 0.05, 0.09), FLAME_OUTER, emissive=True))
        boxes.append(_spec((ax - 0.10, base_y + 0.895, az + 0.09), (0.24, 0.04, 0.04), TIMBER_PALE))
        boxes.append(_spec((ax - 0.22, base_y + 0.895, az + 0.09), (0.09, 0.07, 0.13), IRON_DARK))
        # Hooped oak quench barrel (`cx + 0.46, cz - 0.34`)
        bx, bz = cx + 0.46, cz - 0.34
        boxes.append(_spec((bx, base_y + 0.34, bz), (0.48, 0.68, 0.48), TIMBER_MID))
        boxes.append(_spec((bx, base_y + 0.20, bz), (0.52, 0.06, 0.52), IRON_DARK))
        boxes.append(_spec((bx, base_y + 0.52, bz), (0.52, 0.06, 0.52), IRON_DARK))
        boxes.append(_spec((bx, base_y + 0.695, bz), (0.40, 0.03, 0.40), (74, 134, 168)))
        # Timber ingot bench (`cz + 0.56`) with stacked copper & steel ingots
        boxes.append(_spec((cx, base_y + 0.22, cz + 0.56), (1.32, 0.44, 0.48), TIMBER_WARM))
        for ix, rgb in ((-0.38, COPPER_ORE), (-0.12, COPPER_ORE), (0.16, STEEL_BRIGHT), (0.42, BRASS_GOLD)):
            boxes.append(_spec((cx + ix, base_y + 0.485, cz + 0.56), (0.20, 0.09, 0.30), rgb))

    elif guild_id == "greenhand":
        # Botanical Shingle-Hooded Herb Drying Pergola + Wicker Baskets & Apothecary Elixir Bottles
        for sx in (-0.64, 0.64):
            boxes.append(_spec((cx + sx, base_y + 0.86, cz - 0.10), (0.14, 1.72, 0.14), TIMBER_DARK))
        boxes.append(_spec((cx, base_y + 1.44, cz - 0.10), (1.14, 0.07, 0.07), TIMBER_WARM))
        boxes.append(_spec((cx, base_y + 0.88, cz - 0.10), (1.14, 0.07, 0.07), TIMBER_WARM))
        _emit_shingled_gable_roof(
            boxes, cx=cx, cz=cz - 0.10, eave_y=base_y + 1.72, span_x=1.56, half_span_z=0.42,
            pitch_deg=24.0, courses=2, cols=3, seed_tag="gh_hood"
        )
        herb_colors = ((84, 162, 88), (206, 168, 58), (146, 92, 184), (186, 68, 72))
        for r_i, (py, xs) in enumerate(((base_y + 1.40, (-0.42, -0.14, 0.14, 0.42)), (base_y + 0.84, (-0.28, 0.0, 0.28)))):
            for idx, hx in enumerate(xs):
                rgb = herb_colors[(idx + r_i * 2) % len(herb_colors)]
                boxes.append(_spec((cx + hx, py - 0.04, cz - 0.10), (0.04, 0.08, 0.04), ROPE_HEMP))
                boxes.append(_spec((cx + hx, py - 0.19, cz - 0.10), (0.15, 0.22, 0.14), rgb))
        # Apothecary worktable & glowing elixir flasks (`cz + 0.60`)
        boxes.append(_spec((cx - 0.24, base_y + 0.24, cz + 0.60), (0.82, 0.48, 0.44), TIMBER_WARM))
        boxes.append(_spec((cx - 0.40, base_y + 0.59, cz + 0.60), (0.12, 0.22, 0.12), (96, 198, 128), emissive=True))
        boxes.append(_spec((cx - 0.14, base_y + 0.61, cz + 0.60), (0.13, 0.26, 0.13), AMETHYST_ORE, emissive=True))
        boxes.append(_spec((cx + 0.44, base_y + 0.16, cz + 0.56), (0.38, 0.32, 0.34), WICKER))
        boxes.append(_spec((cx + 0.44, base_y + 0.35, cz + 0.56), (0.30, 0.06, 0.26), (92, 168, 96)))

    elif guild_id in ("tidecallers", "lanternreed"):
        # Cedar Fish-Smoking Rack + Hanging Silver/Coral Catch + Wicker Creels & Sea/Fen Lantern Post
        is_sea = guild_id == "tidecallers"
        for sx in (-0.60, 0.60):
            boxes.append(_spec((cx + sx, base_y + 0.78, cz - 0.14), (0.13, 1.56, 0.13), TIMBER_MID))
        boxes.append(_spec((cx, base_y + 1.58, cz - 0.14), (1.42, 0.10, 0.16), TIMBER_DARK))
        boxes.append(_spec((cx, base_y + 1.32, cz - 0.14), (1.07, 0.07, 0.07), TIMBER_PALE))
        fish_tones = ((118, 164, 192), (218, 124, 92), (96, 178, 148), (198, 174, 96))
        for idx, fx in enumerate((-0.38, -0.13, 0.13, 0.38)):
            frgb = fish_tones[idx % len(fish_tones)]
            boxes.append(_spec((cx + fx, base_y + 1.24, cz - 0.14), (0.04, 0.09, 0.04), ROPE_HEMP))
            boxes.append(_spec((cx + fx, base_y + 1.03, cz - 0.14), (0.13, 0.32, 0.08), frgb))
            boxes.append(_spec((cx + fx, base_y + 0.83, cz - 0.14), (0.17, 0.08, 0.05), _clamp_rgb(frgb, -18)))
        # Low smoking ember pan below hanging fish + slatted lobster/eel creel trap (`cz + 0.56`)
        boxes.append(_spec((cx, base_y + 0.06, cz - 0.14), (0.84, 0.12, 0.44), STONE_CHAR))
        boxes.append(_spec((cx, base_y + 0.14, cz - 0.14), (0.64, 0.04, 0.28), EMBER_BED, emissive=True))
        boxes.append(_spec((cx - 0.28, base_y + 0.20, cz + 0.56), (0.68, 0.40, 0.44), WICKER))
        boxes.append(_spec((cx - 0.28, base_y + 0.43, cz + 0.56), (0.72, 0.06, 0.48), TIMBER_DARK))
        glow_rgb = (108, 224, 238) if is_sea else LANTERN_GLOW
        boxes.append(_spec((cx + 0.48, base_y + 0.66, cz + 0.58), (0.09, 1.32, 0.09), TIMBER_DARK))
        boxes.append(_spec((cx + 0.48, base_y + 1.42, cz + 0.58), (0.18, 0.20, 0.18), glow_rgb, emissive=True))

    else:  # "wayfarers"
        # Bowed-Canvas Covered Merchant Wagon on 4 Iron-Rimmed Wheels + Brass Coach Lantern & Strongbox
        # 4 wheels at `x = cx ± 0.52`, `z = cz ± 0.48` (strictly outside wagon bed `x in [-0.46, +0.46]`)
        for wx in (-0.54, 0.54):
            for wz in (-0.42, 0.42):
                boxes.append(_spec((cx + wx, base_y + 0.26, cz + wz), (0.08, 0.52, 0.52), TIMBER_DARK))
                boxes.append(_spec((cx + wx + (0.055 if wx > 0 else -0.055), base_y + 0.26, cz + wz), (0.03, 0.16, 0.16), IRON_MID))
        # Timber wagon bed (`y in [base_y + 0.24, base_y + 0.56]`, `x in [-0.46, +0.46]`, `z in [-0.72, +0.72]`)
        boxes.append(_spec((cx, base_y + 0.40, cz), (0.92, 0.32, 1.44), TIMBER_WARM))
        boxes.append(_spec((cx, base_y + 0.59, cz), (0.98, 0.06, 1.50), IRON_DARK))
        # Stepped arched canvas tilt canopy (`y >= base_y + 0.62`, zero Z-fighting arched vault!)
        boxes.append(_spec((cx, base_y + 0.88, cz), (0.94, 0.52, 1.38), CANVAS_CREAM))
        boxes.append(_spec((cx, base_y + 1.21, cz), (0.76, 0.14, 1.34), CANVAS_TAN))
        boxes.append(_spec((cx, base_y + 1.32, cz), (0.48, 0.08, 1.30), CANVAS_CREAM))
        # Brass coach lantern on front-left corner (`cz - 0.80`) & iron-bound strongbox inside rear tailgate
        boxes.append(_spec((cx - 0.36, base_y + 0.88, cz - 0.78), (0.13, 0.18, 0.13), LANTERN_GLOW, emissive=True))
        boxes.append(_spec((cx - 0.36, base_y + 0.99, cz - 0.78), (0.17, 0.04, 0.17), BRASS))


# --- Five Full Architectural Stage Builders ----------------------------------------------------------------
def raider_camp_boxes() -> list[BoxSpec]:
    """Stage 0: Entrenched Raider Encampment — spiked chevrons, horned skull war-totem, overturned looted wagon."""
    boxes: list[BoxSpec] = []
    cx, cz = -0.45, 0.70
    # Scorched stone-and-ash encampment pad
    _emit_flagstone_pad(
        boxes, cx=cx, cz=cz, width=2.90, depth=2.24, top_y=0.12,
        base_rgb=STONE_CHAR, curb_rgb=ASH_GREY, mortar_rgb=SOOT_BLACK, rows=2, cols=3, seed_tag="raider_pad"
    )
    by = 0.15

    # Outward-leaning sharpened timber barricade stakes (`construct-buildings` vertical lean signs!)
    for sx in (-1.05, -0.52, 0.52, 1.05):
        boxes.append(_spec((cx + sx, by + 0.52, cz - 0.88), (0.15, 1.12, 0.15), TIMBER_DARK, rot=(-22.0, 0.0, 0.0)))
        boxes.append(_spec((cx + sx, by + 1.08, cz - 1.10), (0.09, 0.22, 0.09), TIMBER_PALE, rot=(-22.0, 0.0, 0.0)))
    # Lashed horizontal iron-spiked cross-beam behind front stakes
    boxes.append(_spec((cx, by + 0.44, cz - 0.68), (2.36, 0.13, 0.13), TIMBER_CHAR))
    for sz in (-0.30, 0.32):
        boxes.append(_spec((cx - 1.22, by + 0.50, cz + sz), (0.15, 1.08, 0.15), TIMBER_DARK, rot=(0.0, 0.0, -20.0)))
        boxes.append(_spec((cx + 1.22, by + 0.50, cz + sz), (0.15, 1.08, 0.15), TIMBER_DARK, rot=(0.0, 0.0, 20.0)))

    # Towering Raider Horned Skull War-Totem (`cx, cz + 0.25`)
    tx, tz = cx, cz + 0.28
    boxes.append(_spec((tx, by + 0.20, tz), (0.64, 0.40, 0.64), STONE_CHAR))
    boxes.append(_spec((tx, by + 1.38, tz), (0.16, 2.36, 0.16), TIMBER_DARK))
    boxes.append(_spec((tx, by + 1.98, tz), (1.42, 0.12, 0.12), TIMBER_MID))
    # Tattered crimson war-pennants hanging from cross-spar (`z = tz - 0.13`, clear of post & skull)
    for sx, h_pen in ((-0.52, 0.88), (0.52, 0.76)):
        boxes.append(_spec((tx + sx, by + 1.92 - h_pen * 0.5, tz - 0.11), (0.26, h_pen, 0.04), RAIDER_CRIMSON))
        boxes.append(_spec((tx + sx, by + 1.92 - h_pen - 0.07, tz - 0.11), (0.16, 0.14, 0.03), RAIDER_TATTER))
    # Bleached horned beast skull mounted proud on totem front (`add-game-content` stepped skull/jaw/horn planes!)
    sk_y = by + 2.26
    boxes.append(_spec((tx, sk_y, tz - 0.18), (0.38, 0.34, 0.28), BONE_PALE))          # cranium (`z in [-0.32, -0.04]`)
    boxes.append(_spec((tx, sk_y - 0.22, tz - 0.15), (0.24, 0.10, 0.20), BONE_AGED))   # recessed lower jaw
    for sx in (-1.0, 1.0):
        boxes.append(_spec((tx + sx * 0.10, sk_y + 0.02, tz - 0.335), (0.09, 0.09, 0.03), SOOT_BLACK))  # eye sockets
        boxes.append(_spec((tx + sx * 0.09, sk_y + 0.02, tz - 0.356), (0.04, 0.04, 0.02), EMBER_BED, emissive=True))
        boxes.append(_spec((tx + sx * 0.30, sk_y + 0.12, tz - 0.18), (0.22, 0.10, 0.10), BONE_AGED))    # horn base
        boxes.append(_spec((tx + sx * 0.43, sk_y + 0.25, tz - 0.18), (0.10, 0.22, 0.074), BONE_PALE))   # horn tip

    # Overturned Looted Wagon & Spilled Crates on East apron `(1.90, 0.55)`
    wx, wz = 1.90, 0.55
    boxes.append(_spec((wx, -0.12, wz), (1.68, 0.34, 1.44), STONE_CHAR))
    boxes.append(_spec((wx - 0.08, 0.34, wz), (1.16, 0.22, 0.86), TIMBER_MID, rot=(0.0, 0.0, 18.0)))
    boxes.append(_spec((wx + 0.52, 0.36, wz - 0.48), (0.56, 0.56, 0.09), TIMBER_DARK, rot=(14.0, 0.0, 0.0)))
    boxes.append(_spec((wx - 0.48, 0.20, wz + 0.42), (0.42, 0.32, 0.42), TIMBER_WARM))

    # Crude spiked skull marker at `(1.65, -1.85)`
    mx, mz = 1.65, -1.85
    boxes.append(_spec((mx, -0.06, mz), (0.58, 0.32, 0.58), STONE_CHAR))
    boxes.append(_spec((mx, 0.72, mz), (0.12, 1.24, 0.12), TIMBER_CHAR))
    boxes.append(_spec((mx, 1.12, mz - 0.09), (0.48, 0.28, 0.05), RAIDER_CRIMSON))
    boxes.append(_spec((mx, 1.40, mz), (0.20, 0.20, 0.20), BONE_PALE))
    return boxes


def bivouac_boxes() -> list[BoxSpec]:
    """Stage 1: Surveyor's Bivouac — A-frame canvas tent, map table, sighting transit & charter post."""
    boxes: list[BoxSpec] = []
    tx, tz = -0.35, 0.78
    _emit_flagstone_pad(
        boxes, cx=tx, cz=tz, width=2.84, depth=2.28, top_y=0.12,
        base_rgb=STONE_BASE, curb_rgb=STONE_CURB, rows=2, cols=3, seed_tag="biv_pad"
    )
    by = 0.152

    # Tailored A-Frame Surveyor's Canvas Tent (`Z`-axis ridge; `construct-buildings` vertical tent panel law:
    # `-X` panel uses `rot_z = +lean`, `+X` panel uses `rot_z = -lean`!)
    lean_deg = 32.0
    rad = math.radians(lean_deg)
    panel_h = 1.64
    half_base_x = 0.5 * panel_h * math.sin(rad) + 0.42
    panel_cy = by + 0.5 * panel_h * math.cos(rad)
    tent_d = 1.84
    for sgn_x in (-1.0, 1.0):
        px = tx + sgn_x * (half_base_x - 0.5 * panel_h * math.sin(rad))
        rot_z = -sgn_x * lean_deg  # sgn_x = -1 -> +32°; sgn_x = +1 -> -32°
        p_depth = tent_d if sgn_x < 0 else (tent_d - 0.030)
        boxes.append(_spec((px, panel_cy, tz), (0.07, panel_h, p_depth), CANVAS_CREAM, rot=(0.0, 0.0, rot_z)))
        # Outer canvas reinforcing seam rib stepped proud along panel normal (`±X,+Y`)
        nx = sgn_x * math.cos(rad)
        ny = math.sin(rad)
        for rz in (-0.56, 0.0, 0.56):
            boxes.append(
                _spec(
                    (px + nx * 0.055, panel_cy + ny * 0.055, tz + rz),
                    (0.03, panel_h * 0.94, 0.08),
                    CANVAS_TAN,
                    rot=(0.0, 0.0, rot_z),
                )
            )
        # Timber tent-peg stakes along outer eaves
        for rz in (-0.72, 0.72):
            boxes.append(_spec((tx + sgn_x * (half_base_x + 0.16), by + 0.10, tz + rz), (0.08, 0.22, 0.08), TIMBER_WARM))

    apex_y = by + panel_h * math.cos(rad)
    # Proud dark-timber ridge pole (`tent_d + 0.28`) & rear upright tent pole (`sx=0.08` stepped inside `0.11` ridge)
    boxes.append(_spec((tx, apex_y + 0.05, tz), (0.11, 0.11, tent_d + 0.28), TIMBER_DARK))
    boxes.append(_spec((tx, by + (apex_y - by) * 0.5, tz + tent_d * 0.5 + 0.06), (0.08, apex_y - by, 0.08), TIMBER_DARK))
    # Back canvas gable closure wall (recessed inside `tz + tent_d * 0.5 - 0.06`, stepped strips strictly under slope)
    boxes.append(_spec((tx, by + 0.36, tz + 0.84), (1.04, 0.72, 0.06), CANVAS_SHADOW))
    boxes.append(_spec((tx, by + 0.92, tz + 0.84), (0.54, 0.40, 0.06), CANVAS_SHADOW))

    # Inside open tent mouth (`tz - 0.30`): Field Drafting Table with Unrolled Map, Brass Compass & Bedroll!
    boxes.append(_spec((tx - 0.28, by + 0.28, tz - 0.20), (0.54, 0.56, 0.44), TIMBER_WARM))
    boxes.append(_spec((tx - 0.28, by + 0.58, tz - 0.20), (0.42, 0.03, 0.32), PARCHMENT))
    boxes.append(_spec((tx - 0.16, by + 0.615, tz - 0.14), (0.09, 0.04, 0.09), BRASS_GOLD))
    boxes.append(_spec((tx + 0.30, by + 0.12, tz + 0.10), (0.42, 0.24, 1.12), LEATHER_BROWN))  # bedroll
    boxes.append(_spec((tx + 0.30, by + 0.26, tz + 0.48), (0.38, 0.08, 0.26), CANVAS_CREAM))   # pillow roll
    # Warm tent-ridge brass lantern suspended inside front opening
    boxes.append(_spec((tx, apex_y - 0.22, tz - 0.74), (0.13, 0.18, 0.13), LANTERN_GLOW, emissive=True))
    boxes.append(_spec((tx, apex_y - 0.10, tz - 0.74), (0.17, 0.04, 0.17), BRASS))

    # East apron `(1.85, 0.55)`: Surveyor's Brass Sighting Transit on Tripod + Supply Crates + Range Pole
    sx, sz = 1.85, 0.55
    _emit_flagstone_pad(boxes, cx=sx, cz=sz, width=1.34, depth=1.18, top_y=0.10, rows=2, cols=2, seed_tag="biv_east")
    boxes.append(_spec((sx - 0.24, 0.36, sz + 0.16), (0.52, 0.46, 0.52), TIMBER_MID))
    boxes.append(_spec((sx - 0.24, 0.74, sz + 0.18), (0.38, 0.30, 0.36), LEATHER_BROWN))
    # Brass surveyor theodolite on slender stand (`sx + 0.30, sz - 0.16`) + red/white range pole
    boxes.append(_spec((sx + 0.28, 0.56, sz - 0.16), (0.10, 0.86, 0.10), TIMBER_DARK))
    boxes.append(_spec((sx + 0.28, 1.04, sz - 0.16), (0.14, 0.10, 0.30), BRASS_GOLD))
    boxes.append(_spec((sx + 0.48, 0.78, sz + 0.34), (0.06, 1.30, 0.06), PARCHMENT))
    boxes.append(_spec((sx + 0.48, 1.32, sz + 0.46), (0.03, 0.16, 0.20), RAIDER_CRIMSON))

    # Charter Notice Post (`1.65, -1.85`)
    _emit_charter_post(boxes, cx=1.65, cz=-1.85, ornate=False)
    return boxes


def _emit_signal_beacon(
    boxes: list[BoxSpec],
    *,
    bx: float,
    bz: float,
    guild_id: str = "wayfarers",
) -> None:
    """Emit a tall stone-and-iron watchtower signal brazier beacon visible across the biome."""
    primary_rgb, trim_rgb, _ = _guild_palette(guild_id)
    # Stone base plinth + stepped collar (zero coplanar faces)
    boxes.append(_spec((bx, 0.16, bz), (0.62, 0.56, 0.62), STONE_BASE))
    boxes.append(_spec((bx, 0.52, bz), (0.46, 0.16, 0.46), STONE_QUOIN))
    # Tall iron-banded signal mast rising to y = 5.95
    boxes.append(_spec((bx, 3.28, bz), (0.18, 5.36, 0.18), TIMBER_DARK))
    for band_y in (1.45, 2.85, 4.25, 5.45):
        boxes.append(_spec((bx, band_y, bz), (0.24, 0.09, 0.24), IRON_DARK))
    # Pennant tab beneath brazier
    boxes.append(_spec((bx + 0.36, 5.05, bz), (0.50, 0.28, 0.04), primary_rgb))
    boxes.append(_spec((bx + 0.64, 5.05, bz), (0.06, 0.22, 0.06), trim_rgb))
    # Iron brazier bowl & glowing signal beacon flame (y = 5.96..6.86)
    boxes.append(_spec((bx, 6.02, bz), (0.52, 0.12, 0.52), IRON_DARK))
    for sx in (-0.28, 0.28):
        boxes.append(_spec((bx + sx, 6.24, bz), (0.06, 0.32, 0.56), IRON_MID))
    for sz in (-0.28, 0.28):
        boxes.append(_spec((bx, 6.24, bz + sz), (0.48, 0.32, 0.06), IRON_MID))
    boxes.append(_spec((bx, 6.20, bz), (0.38, 0.18, 0.38), EMBER_BED, emissive=True, fx_tag="ember"))
    boxes.append(_spec((bx, 6.52, bz), (0.30, 0.44, 0.30), FLAME_OUTER, emissive=True, fx_tag="flame"))
    boxes.append(_spec((bx, 6.72, bz), (0.16, 0.30, 0.16), FLAME_CORE, emissive=True, fx_tag="flame"))


def waystation_boxes(sponsor_guild: str = "wayfarers") -> list[BoxSpec]:
    """Stage 2: Fortified Guild Waystation — masonry plinth, timber watchtower, palisade, guild standard & cart."""
    boxes: list[BoxSpec] = []
    wx, wz = -0.55, 0.78
    primary_rgb, trim_rgb, _ = _guild_palette(sponsor_guild)

    # Ashlar-dressed stone foundation plinth (`y in [-0.38, 0.58]`, `width=2.36`, `depth=2.12`)
    plinth_w, plinth_d = 2.36, 2.12
    boxes.append(_spec((wx, 0.10, wz), (plinth_w, 0.96, plinth_d), MORTAR_DARK))
    _emit_corner_quoins(boxes, cx=wx, cz=wz, width=plinth_w, depth=plinth_d, y0=0.04, y1=0.56, rows=2)
    _emit_ashlar_wall_z(boxes, cx=wx, z_outer=wz - plinth_d * 0.5, normal_sign=-1.0, width=plinth_w, y0=0.04, y1=0.56, rows=2, cols=3, seed_tag="ws_fz")
    _emit_ashlar_wall_z(boxes, cx=wx, z_outer=wz + plinth_d * 0.5, normal_sign=1.0, width=plinth_w, y0=0.04, y1=0.56, rows=2, cols=3, seed_tag="ws_bz")
    _emit_ashlar_wall_x(boxes, x_outer=wx - plinth_w * 0.5, cz=wz, normal_sign=-1.0, depth=plinth_d, y0=0.04, y1=0.56, rows=2, cols=2, seed_tag="ws_lx")
    _emit_ashlar_wall_x(boxes, x_outer=wx + plinth_w * 0.5, cz=wz, normal_sign=1.0, depth=plinth_d, y0=0.04, y1=0.56, rows=2, cols=2, seed_tag="ws_rx")
    # Plinth plank floor deck (`y in [0.58, 0.66]`)
    boxes.append(_spec((wx, 0.62, wz), (plinth_w + 0.12, 0.08, plinth_d + 0.12), TIMBER_MID))
    deck_y = 0.66

    # Four Heavy Corner Watchtower Posts rising from iron plinth shoes (`y = 0.66..0.88` shoes, `0.88..3.06` posts)
    post_dx, post_dz = 0.96, 0.84
    for sx in (-1.0, 1.0):
        for sz in (-1.0, 1.0):
            px = wx + sx * post_dx
            pz = wz + sz * post_dz
            boxes.append(_spec((px, deck_y + 0.11, pz), (0.24, 0.22, 0.24), IRON_DARK))
            boxes.append(_spec((px, deck_y + 1.31, pz), (0.18, 2.18, 0.18), TIMBER_DARK))

    # Ground-level sheltered supply alcove under watch-deck (back wall cleanly between iron shoes `[-0.80, +0.80]`)
    boxes.append(_spec((wx, deck_y + 0.62, wz + post_dz), (1.56, 1.24, 0.10), TIMBER_MID))
    boxes.append(_spec((wx - 0.42, deck_y + 0.24, wz + 0.28), (0.52, 0.48, 0.52), TIMBER_WARM))
    boxes.append(_spec((wx + 0.36, deck_y + 0.30, wz + 0.32), (0.46, 0.60, 0.46), TIMBER_PALE))

    # Elevated Lookout Deck (`y in [1.94, 2.06]`) + Crenellated Timber Breastwork Parapets (`y in [2.06, 2.60]`)
    up_y = 2.00
    boxes.append(_spec((wx, up_y, wz), (2.26, 0.12, 2.02), TIMBER_WARM))
    # Front/back parapets (`x` span cleanly inside corner posts `[-0.87, +0.87]`)
    for sz in (-1.0, 1.0):
        boxes.append(_spec((wx, 2.30, wz + sz * post_dz), (1.70, 0.48, 0.10), TIMBER_MID))
        boxes.append(_spec((wx, 2.57, wz + sz * post_dz), (1.74, 0.06, 0.14), TIMBER_DARK))
    # Left/right parapets (`z` span cleanly inside corner posts `[-0.75, +0.75]`; gap on East for ladder!)
    boxes.append(_spec((wx - post_dx, 2.30, wz), (0.10, 0.48, 1.46), TIMBER_MID))
    boxes.append(_spec((wx - post_dx, 2.57, wz), (0.14, 0.06, 1.50), TIMBER_DARK))
    # Guild shield mounted proud on front (`-Z`) parapet (`z = wz - post_dz - 0.08`)
    sh_z = wz - post_dz - 0.08
    boxes.append(_spec((wx, 2.32, sh_z), (0.50, 0.54, 0.05), primary_rgb))
    _emit_guild_emblem_z(boxes, guild_id=sponsor_guild, cx=wx, cy=2.32, z_face=sh_z - 0.025, normal_sign=-1.0, trim_rgb=trim_rgb, scale=0.80)

    # Exterior Timber Ladder on East side (`x = wx + post_dx + 0.16`)
    lx = wx + post_dx + 0.16
    for lz_rail in (-0.24, 0.24):
        boxes.append(_spec((lx, 1.38, wz + lz_rail), (0.07, 1.56, 0.07), TIMBER_DARK))
    for ry in (0.82, 1.12, 1.42, 1.72, 2.02):
        boxes.append(_spec((lx, ry, wz), (0.05, 0.05, 0.40), TIMBER_PALE))

    # Flanking West Crenellated Log Palisade Wing (`x in [wx - 1.70, wx - 1.24]`)
    for idx, px in enumerate((wx - 1.32, wx - 1.50, wx - 1.68)):
        ph = 1.68 if (idx % 2 == 0) else 1.48
        boxes.append(_spec((px, -0.10 + ph * 0.5, wz - 0.20), (0.15, ph, 0.16), TIMBER_DARK))
    boxes.append(_spec((wx - 1.50, 0.86, wz - 0.31), (0.54, 0.10, 0.05), IRON_MID))

    # Pitched Staggered-Shingle Watchtower Gable Roof (`eave_y = 3.06`) + Hanging Watch Lantern
    boxes.append(_spec((wx, 3.02, wz - post_dz), (2.28, 0.12, 0.16), TIMBER_DARK))
    boxes.append(_spec((wx, 3.02, wz + post_dz), (2.28, 0.12, 0.16), TIMBER_DARK))
    _emit_shingled_gable_roof(
        boxes, cx=wx, cz=wz, eave_y=3.08, span_x=2.56, half_span_z=1.18,
        pitch_deg=26.0, courses=3, cols=4, seed_tag=f"ws_roof_{sponsor_guild}"
    )
    # Watch-lantern hanging off South-West corner beam
    boxes.append(_spec((wx - post_dx, 2.94, wz - post_dz - 0.26), (0.10, 0.08, 0.34), IRON_DARK))
    boxes.append(_spec((wx - post_dx, 2.74, wz - post_dz - 0.38), (0.16, 0.22, 0.16), LANTERN_GLOW, emissive=True))
    boxes.append(_spec((wx - post_dx, 2.88, wz - post_dz - 0.38), (0.22, 0.05, 0.22), BRASS))

    # Towering Guild Standard (`wx + 1.46, wz - 1.12` cleanly outside plinth ashlar & eave beam)
    _emit_guild_banner(boxes, guild_id=sponsor_guild, px=wx + 1.46, pz=wz - 1.12, base_y=0.0, pole_h=3.85)

    # East Apron `(2.05, 0.62)`: Two-Wheel Supply Handcart & Hooped Barrels
    cx_e, cz_e = 2.05, 0.62
    _emit_flagstone_pad(boxes, cx=cx_e, cz=cz_e, width=1.56, depth=1.82, top_y=0.10, rows=2, cols=2, seed_tag="ws_cart")
    for sgn_x in (-0.52, 0.52):
        boxes.append(_spec((cx_e + sgn_x, 0.38, cz_e + 0.10), (0.08, 0.52, 0.52), TIMBER_DARK))
    boxes.append(_spec((cx_e, 0.42, cz_e + 0.10), (0.94, 0.24, 1.04), TIMBER_WARM))
    boxes.append(_spec((cx_e - 0.20, 0.74, cz_e + 0.20), (0.42, 0.40, 0.42), TIMBER_MID))
    boxes.append(_spec((cx_e + 0.22, 0.78, cz_e - 0.10), (0.38, 0.48, 0.38), primary_rgb))

    # Ornate Guild Charter Board (`1.65, -1.85`)
    _emit_charter_post(boxes, cx=1.65, cz=-1.85, guild_id=sponsor_guild, ornate=True)
    return boxes


def thriving_post_boxes(sponsor_guild: str = "wayfarers") -> list[BoxSpec]:
    """Stage 3: Thriving Stone-and-Timber Frontier Post — ashlar pavilion, slate roof, chimney & guild workshop."""
    boxes: list[BoxSpec] = []
    px, pz = -0.62, 0.82
    primary_rgb, trim_rgb, dark_rgb = _guild_palette(sponsor_guild)

    # Monumental Sunk Flagstone Courtyard Plinth (`width=3.60`, `depth=2.84`, `top_y=0.22`)
    _emit_flagstone_pad(
        boxes, cx=px, cz=pz, width=3.60, depth=2.84, top_y=0.22,
        base_rgb=STONE_BASE, curb_rgb=STONE_CURB, rows=3, cols=4, seed_tag=f"tp_pad_{sponsor_guild}"
    )
    floor_y = 0.254

    # Back & West Ashlar Masonry Bastion Walls (`y in [0.24, 2.26]`) framing an open South-East Wayfarer Pavilion!
    # Back (`+Z`) wall: `z in [pz + 0.94, pz + 1.28]`, `width = 3.24`
    bw_cz = pz + 1.11
    bw_w, bw_d = 3.24, 0.34
    boxes.append(_spec((px, 1.25, bw_cz), (bw_w, 2.02, bw_d), MORTAR_DARK))
    _emit_corner_quoins(
        boxes, cx=px, cz=bw_cz, width=bw_w, depth=bw_d, y0=0.28, y1=2.22, rows=4,
        corners=((-1, -1), (1, -1), (-1, 1), (1, 1)),
    )
    _emit_ashlar_wall_z(
        boxes, cx=px, z_outer=bw_cz + bw_d * 0.5, normal_sign=1.0, width=bw_w,
        y0=0.28, y1=2.22, rows=4, cols=4, seed_tag="tp_back_out"
    )
    _emit_ashlar_wall_z(
        boxes, cx=px, z_outer=bw_cz - bw_d * 0.5, normal_sign=-1.0, width=bw_w,
        y0=0.28, y1=2.22, rows=4, cols=4, seed_tag="tp_back_in"
    )

    # West (`-X`) masonry wing wall stopping cleanly at back wall's South face (`z <= bw_cz - bw_d/2 - 0.06` -> zero overlap!)
    ww_cx = px - 1.45
    ww_z0 = pz - 1.06
    ww_z1 = bw_cz - bw_d * 0.5 - 0.06
    ww_d = ww_z1 - ww_z0
    ww_cz = 0.5 * (ww_z0 + ww_z1)
    boxes.append(_spec((ww_cx, 1.25, ww_cz), (0.34, 2.02, ww_d), MORTAR_DARK))
    _emit_corner_quoins(
        boxes, cx=ww_cx, cz=ww_cz, width=0.34, depth=ww_d, y0=0.28, y1=2.22, rows=4,
        corners=((-1, -1), (1, -1)),
    )
    _emit_ashlar_wall_x(
        boxes, x_outer=ww_cx - 0.17, cz=ww_cz, normal_sign=-1.0, depth=ww_d,
        y0=0.28, y1=2.22, rows=4, cols=3, inset_even=0.20, inset_odd=0.28, seed_tag="tp_west_out"
    )
    _emit_ashlar_wall_x(
        boxes, x_outer=ww_cx + 0.17, cz=ww_cz, normal_sign=1.0, depth=ww_d,
        y0=0.28, y1=2.22, rows=4, cols=3, inset_even=0.20, inset_odd=0.28, seed_tag="tp_west_in"
    )
    # Framed stained-amber lancet window set proud (`+0.065u` proud of ashlar faces!) into West masonry wall
    boxes.append(_spec((ww_cx, 1.38, ww_cz), (0.50, 0.72, 0.46), STONE_QUOIN))
    boxes.append(_spec((ww_cx, 1.38, ww_cz), (0.54, 0.54, 0.26), LANTERN_GLOW, emissive=True))

    # Front-Right & Front-Center Heavy Carved Timber Pavilion Columns (`z = pz - 1.02`) with Stone Bases & Corbels
    for col_x in (px - 0.10, px + 1.42):
        boxes.append(_spec((col_x, floor_y + 0.14, pz - 1.02), (0.32, 0.28, 0.32), STONE_QUOIN))
        boxes.append(_spec((col_x, floor_y + 1.02, pz - 1.02), (0.20, 1.48, 0.20), TIMBER_DARK))
        boxes.append(_spec((col_x, floor_y + 1.84, pz - 1.02), (0.30, 0.16, 0.34), TIMBER_WARM))
    # East Rear Column (`px + 1.42, pz + 0.10`)
    boxes.append(_spec((px + 1.42, floor_y + 0.14, pz + 0.10), (0.32, 0.28, 0.32), STONE_QUOIN))
    boxes.append(_spec((px + 1.42, floor_y + 1.02, pz + 0.10), (0.20, 1.48, 0.20), TIMBER_DARK))

    # Interior Wayfarer Counter, Supply Shelf, Brass Scales, Ledger Tome & Glowing Hearth Sconce!
    boxes.append(_spec((px + 0.24, floor_y + 0.44, pz + 0.46), (1.76, 0.88, 0.48), TIMBER_MID))
    boxes.append(_spec((px + 0.24, floor_y + 0.92, pz + 0.46), (1.86, 0.08, 0.56), TIMBER_PALE))
    boxes.append(_spec((px - 0.26, floor_y + 1.01, pz + 0.44), (0.34, 0.10, 0.26), primary_rgb))  # guild ledger book
    boxes.append(_spec((px - 0.26, floor_y + 1.07, pz + 0.44), (0.28, 0.02, 0.22), PARCHMENT))
    boxes.append(_spec((px + 0.32, floor_y + 1.08, pz + 0.46), (0.06, 0.24, 0.06), BRASS_GOLD))  # brass scale pillar
    boxes.append(_spec((px + 0.32, floor_y + 1.21, pz + 0.46), (0.30, 0.04, 0.04), BRASS_GOLD))
    boxes.append(_spec((px + 0.78, floor_y + 1.08, pz + 0.46), (0.14, 0.24, 0.14), LANTERN_GLOW, emissive=True))
    boxes.append(_spec((px + 0.78, floor_y + 1.22, pz + 0.46), (0.18, 0.04, 0.18), BRASS))

    # Upper Timber Eave Ring-Beams (`y in [2.26, 2.40]`) & Multi-Course Staggered Slate Gable Roof
    boxes.append(_spec((px, 2.33, pz - 1.04), (3.44, 0.14, 0.18), TIMBER_DARK))
    boxes.append(_spec((px, 2.33, pz + 1.11), (3.44, 0.14, 0.18), TIMBER_DARK))
    # Stepped gable infill on East/West triangles (strictly inside roof slope!)
    for gx in (px - 1.50, px + 1.50):
        boxes.append(_spec((gx, 2.54, pz + 0.03), (0.14, 0.26, 1.56), TIMBER_MID))
        boxes.append(_spec((gx, 2.82, pz + 0.03), (0.14, 0.24, 0.82), TIMBER_WARM))

    apex_y = _emit_shingled_gable_roof(
        boxes,
        cx=px,
        cz=pz + 0.03,
        eave_y=2.42,
        span_x=3.84,
        half_span_z=1.38,
        pitch_deg=26.0,
        sub_rgb=SLATE_SUB,
        tile_rgb=SLATE_BASE,
        ridge_rgb=STONE_QUOIN,
        courses=4,
        cols=5,
        seed_tag=f"tp_slate_{sponsor_guild}",
    )

    # Stepped Cut-Stone Roof Chimney rising above North-West roof slope (`px - 1.13` clears all shingle seams)
    ch_x, ch_z = px - 1.13, pz + 0.72
    boxes.append(_spec((ch_x, apex_y + 0.06, ch_z), (0.50, 0.68, 0.54), STONE_BASE))
    boxes.append(_spec((ch_x, apex_y + 0.46, ch_z), (0.64, 0.12, 0.66), STONE_QUOIN))
    boxes.append(_spec((ch_x, apex_y + 0.56, ch_z), (0.38, 0.08, 0.38), SOOT_BLACK))
    boxes.append(_spec((ch_x, apex_y + 0.62, ch_z), (0.24, 0.04, 0.24), EMBER_BED, emissive=True))

    # Twin Heraldic Guild Banners flanking the Pavilion Front + Central Eave Crest Shield!
    sh_z = pz - 1.16
    boxes.append(_spec((px - 0.80, 1.88, sh_z), (0.46, 0.76, 0.04), primary_rgb))
    boxes.append(_spec((px - 0.80, 2.24, sh_z - 0.032), (0.50, 0.08, 0.022), dark_rgb))
    _emit_guild_emblem_z(
        boxes, guild_id=sponsor_guild, cx=px - 0.80, cy=1.86, z_face=sh_z - 0.02, normal_sign=-1.0, trim_rgb=trim_rgb, scale=0.80
    )
    _emit_guild_banner(boxes, guild_id=sponsor_guild, px=px + 1.86, pz=pz - 1.62, base_y=0.0, pole_h=5.20)
    # Tall Iron Signal Beacon Brazier (`-2.84, 1.10`) visible across the biome
    _emit_signal_beacon(boxes, bx=-2.84, bz=1.10, guild_id=sponsor_guild)

    # Bespoke Guild-Signature Trade Workshop on East Apron `(2.22, 0.62)`!
    _emit_guild_trade_workshop(boxes, sponsor_guild or "wayfarers")

    # Ornate Guild Charter Kiosk (`1.65, -1.85`)
    _emit_charter_post(boxes, cx=1.65, cz=-1.85, guild_id=sponsor_guild, ornate=True)
    return boxes


def sacked_boxes(former_guild: str = "") -> list[BoxSpec]:
    """Stage 4: Smoldering Sacked Ruins — cracked masonry, collapsed rafters, torn guild banner, smoke & war-totem."""
    boxes: list[BoxSpec] = []
    rx, rz = -0.52, 0.78
    fallen_rgb, _, _ = _guild_palette(former_guild) if former_guild else (DEFAULT_GUILD_RGB, BRASS, TIMBER_DARK)

    # Soot-blackened cracked stone foundation plinth
    _emit_flagstone_pad(
        boxes, cx=rx, cz=rz, width=3.16, depth=2.48, top_y=0.16,
        base_rgb=STONE_CHAR, curb_rgb=ASH_GREY, mortar_rgb=SOOT_BLACK, rows=3, cols=3, seed_tag="sacked_pad"
    )
    by = 0.194

    # Uneven splintered charred corner post stumps with glowing red ember crowns
    stumps = ((-1.16, -0.88, 1.18), (1.12, -0.88, 0.82), (-1.16, 0.88, 1.54), (1.12, 0.88, 0.96))
    for ox, oz, sh in stumps:
        boxes.append(_spec((rx + ox, by + sh * 0.5, rz + oz), (0.20, sh, 0.20), TIMBER_CHAR))
        boxes.append(_spec((rx + ox, by + sh + 0.025, rz + oz), (0.14, 0.05, 0.14), EMBER_BED, emissive=True, fx_tag="ember"))

    # Collapsed charred roof rafters resting on strictly stepped `Y` planes (zero overlap!)
    boxes.append(_spec((rx - 0.15, by + 0.07, rz + 0.10), (1.76, 0.12, 1.14), EMBER_BED, emissive=True, fx_tag="ember"))
    boxes.append(_spec((rx - 0.10, by + 0.22, rz - 0.16), (2.28, 0.14, 0.16), TIMBER_CHAR, rot=(0.0, 18.0, 0.0)))
    boxes.append(_spec((rx + 0.12, by + 0.39, rz + 0.18), (2.14, 0.14, 0.16), TIMBER_DARK, rot=(0.0, -24.0, 0.0)))
    boxes.append(_spec((rx - 0.34, by + 0.56, rz + 0.04), (0.16, 0.12, 1.72), TIMBER_CHAR, rot=(8.0, 0.0, 0.0)))
    # Tumbled masonry ashlar blocks scattered clear of corner stumps
    boxes.append(_spec((rx - 1.32, by + 0.16, rz + 0.10), (0.44, 0.32, 0.36), STONE_BASE, rot=(0.0, 15.0, 0.0)))
    boxes.append(_spec((rx + 0.56, by + 0.14, rz + 0.86), (0.46, 0.28, 0.34), ASH_GREY))

    # Toppled Torn Guild Banner lying across the front flagstones (`rz - 0.86`, clear of ember bed; pole atop cloth)
    boxes.append(_spec((rx + 0.36, by + 0.018, rz - 0.78), (0.62, 0.036, 0.38), fallen_rgb))
    boxes.append(_spec((rx + 0.32, by + 0.064, rz - 0.96), (1.24, 0.05, 0.05), TIMBER_DARK, rot=(0.0, 12.0, 0.0)))

    # Rising smoke wisps + tall distant smoke column (`smoke_0..smoke_11`) visible across the biome
    wisp_specs = (
        (-0.48, 0.62, 0.14, 0.12, 0.54, SMOKE_DARK),
        (0.16, 0.88, -0.18, 0.14, 0.58, ASH_GREY),
        (-0.18, 1.16, 0.24, 0.11, 0.50, (98, 92, 96)),
        (0.38, 1.42, 0.10, 0.13, 0.56, SMOKE_DARK),
        (-0.34, 1.68, -0.12, 0.12, 0.52, ASH_GREY),
        (0.04, 1.94, 0.04, 0.15, 0.60, (108, 100, 98)),
        (-0.08, 2.20, -0.22, 0.11, 0.48, SMOKE_DARK),
        (0.08, 3.15, 0.06, 0.38, 0.66, (54, 52, 58)),
        (-0.14, 4.25, -0.08, 0.48, 0.76, (66, 64, 70)),
        (0.22, 5.45, 0.12, 0.56, 0.82, (78, 76, 82)),
        (-0.18, 6.68, -0.10, 0.64, 0.86, (90, 88, 94)),
        (0.26, 7.92, 0.14, 0.72, 0.88, (102, 100, 106)),
    )
    for w_i, (wx_o, wy_o, wz_o, ww, wh, wrgb) in enumerate(wisp_specs):
        boxes.append(_spec((rx + wx_o, by + wy_o, rz + wz_o), (ww, wh, ww), wrgb, emissive=True, fx_tag=f"smoke_{w_i}"))

    # East Apron `(1.95, 0.58)`: Planted Raider Conquest War-Standard & Smashed Supply Crates
    ex, ez = 1.95, 0.58
    boxes.append(_spec((ex, -0.10, ez), (1.48, 0.34, 1.52), STONE_CHAR))
    boxes.append(_spec((ex - 0.18, 1.18, ez), (0.14, 2.22, 0.14), TIMBER_DARK, rot=(0.0, 0.0, -7.0)))
    boxes.append(_spec((ex + 0.18, 1.78, ez - 0.10), (0.56, 0.78, 0.04), RAIDER_CRIMSON))
    boxes.append(_spec((ex - 0.26, 2.34, ez), (0.28, 0.26, 0.24), BONE_PALE))
    boxes.append(_spec((ex + 0.34, 0.22, ez + 0.34), (0.44, 0.30, 0.42), TIMBER_MID, rot=(0.0, 22.0, 0.0)))

    # Scorched Charter Post (`1.65, -1.85`)
    _emit_charter_post(boxes, cx=1.65, cz=-1.85, guild_id=former_guild, ornate=False)
    return boxes


def _emit_explorer_east_watchtower(boxes: list[BoxSpec], *, cx: float, cz: float, guild_id: str) -> None:
    """Modular Explorer T3+ 2nd Archer Watchtower with raised parapet, pitched roof & guild shield."""
    primary_rgb, trim_rgb, _ = _guild_palette(guild_id)
    # Stone plinth (`y in [-0.36, 0.36]`)
    boxes.append(_spec((cx, 0.0, cz), (1.42, 0.72, 1.32), STONE_BASE))
    boxes.append(_spec((cx, 0.40, cz), (1.50, 0.08, 1.40), TIMBER_MID))
    # 4 corner timber posts (`y in [0.44, 2.74]`)
    for sx in (-0.56, 0.56):
        for sz in (-0.50, 0.50):
            boxes.append(_spec((cx + sx, 1.59, cz + sz), (0.14, 2.30, 0.14), TIMBER_DARK))
    # Elevated archer deck (`y in [1.80, 1.90]`) & 4 breastwork rails cleanly between posts
    boxes.append(_spec((cx, 1.85, cz), (1.36, 0.10, 1.26), TIMBER_WARM))
    for sz in (-0.50, 0.50):
        boxes.append(_spec((cx, 2.12, cz + sz), (0.94, 0.40, 0.08), TIMBER_MID))
    for sx in (-0.56, 0.56):
        boxes.append(_spec((cx + sx, 2.12, cz), (0.08, 0.40, 0.82), TIMBER_MID))
    # Guild shield mounted proud on South (`-Z`) parapet
    boxes.append(_spec((cx, 2.14, cz - 0.58), (0.38, 0.42, 0.04), primary_rgb))
    boxes.append(_spec((cx, 2.14, cz - 0.62), (0.18, 0.18, 0.03), trim_rgb))
    # Compact pitched shingle roof (`eave_y = 2.78`)
    boxes.append(_spec((cx, 2.78, cz - 0.50), (1.46, 0.10, 0.12), TIMBER_DARK))
    boxes.append(_spec((cx, 2.78, cz + 0.50), (1.46, 0.10, 0.12), TIMBER_DARK))
    _emit_shingled_gable_roof(
        boxes, cx=cx, cz=cz, eave_y=2.84, span_x=1.64, half_span_z=0.72,
        pitch_deg=26.0, courses=2, cols=3, seed_tag=f"ewt_{guild_id}"
    )


def _emit_explorer_barracks_forge(boxes: list[BoxSpec], *, cx: float, cz: float, guild_id: str) -> None:
    """Modular Explorer T4+ Frontier Barracks Hut & Field Forge hearth on West-North flank."""
    primary_rgb, _, _ = _guild_palette(guild_id)
    # Flagstone foundation (`y in [-0.36, 0.22]`)
    boxes.append(_spec((cx, -0.07, cz), (1.52, 0.58, 1.34), STONE_BASE))
    boxes.append(_spec((cx, 0.25, cz), (1.42, 0.06, 1.24), STONE_CURB))
    # Timber-framed barracks walls (`y in [0.28, 1.72]`, cleanly between corner posts `cx ± 0.52`, `cz ± 0.40`)
    boxes.append(_spec((cx, 1.00, cz + 0.46), (1.02, 1.44, 0.12), TIMBER_MID))
    boxes.append(_spec((cx - 0.58, 1.00, cz), (0.12, 1.44, 0.78), TIMBER_MID))
    boxes.append(_spec((cx + 0.58, 1.00, cz), (0.12, 1.44, 0.78), TIMBER_MID))
    for sx in (-0.60, 0.60):
        for sz in (-0.48, 0.48):
            boxes.append(_spec((cx + sx, 1.04, cz + sz), (0.16, 1.52, 0.16), TIMBER_DARK))
    # Glowing field forge firebox & iron anvil inside open South bay
    boxes.append(_spec((cx - 0.22, 0.60, cz + 0.06), (0.48, 0.64, 0.44), STONE_CHAR))
    boxes.append(_spec((cx - 0.22, 0.96, cz + 0.06), (0.34, 0.08, 0.30), EMBER_BED, emissive=True, fx_tag="ember"))
    boxes.append(_spec((cx + 0.26, 0.52, cz - 0.04), (0.28, 0.48, 0.24), IRON_DARK))
    boxes.append(_spec((cx + 0.26, 0.80, cz - 0.04), (0.38, 0.08, 0.20), STEEL_BRIGHT))
    # Guild pennant over doorway
    boxes.append(_spec((cx, 1.62, cz - 0.56), (0.42, 0.24, 0.04), primary_rgb))
    # Pitched slate roof
    _emit_shingled_gable_roof(
        boxes, cx=cx, cz=cz, eave_y=1.82, span_x=1.68, half_span_z=0.72,
        pitch_deg=25.0, sub_rgb=SLATE_SUB, tile_rgb=SLATE_BASE, courses=2, cols=3, seed_tag=f"bfg_{guild_id}"
    )


def _emit_masonry_block(
    boxes: list[BoxSpec], *, cx: float, cz: float, width: float, depth: float, y0: float, y1: float,
    bottom_y: float, rows: int, cols_x: int, cols_z: int, seed_tag: str,
) -> None:
    """Solid mortar core from `bottom_y` to `y1`, dressed with ashlar and corner quoins from `y0` up."""
    boxes.append(_spec((cx, (bottom_y + y1) * 0.5, cz), (width, y1 - bottom_y, depth), MORTAR_DARK))
    _emit_corner_quoins(boxes, cx=cx, cz=cz, width=width, depth=depth, y0=y0, y1=y1, rows=rows)
    for sgn, tag in ((-1.0, "a"), (1.0, "b")):
        _emit_ashlar_wall_z(boxes, cx=cx, z_outer=cz + sgn * depth * 0.5, normal_sign=sgn, width=width, y0=y0, y1=y1,
                            rows=rows, cols=cols_x, seed_tag=f"{seed_tag}_z{tag}")
        _emit_ashlar_wall_x(boxes, x_outer=cx + sgn * width * 0.5, cz=cz, normal_sign=sgn, depth=depth, y0=y0, y1=y1,
                            rows=rows, cols=cols_z, seed_tag=f"{seed_tag}_x{tag}")


def _emit_battlements(
    boxes: list[BoxSpec], *, cx: float, cz: float, width: float, depth: float, y: float,
    per_x: int, per_z: int, merlon_h: float = 0.46,
) -> None:
    """Overhanging cornice at `y` with merlons round its edge (`per_x` along each Z side, corners included)."""
    ow, od = width + 0.28, depth + 0.28
    boxes.append(_spec((cx, y + 0.11, cz), (ow, 0.22, od), STONE_QUOIN))
    my, t = y + 0.22 + merlon_h * 0.5, 0.24
    in_x, in_z = ow * 0.5 - 0.03, od * 0.5 - 0.03
    mw = 2.0 * in_x / (2 * per_x - 1)
    md = 2.0 * in_z / (2 * per_z - 1)
    for sgn in (-1.0, 1.0):
        for i in range(per_x):
            boxes.append(_spec((cx - in_x + mw * (2 * i + 0.5), my, cz + sgn * (in_z - t * 0.5)), (mw, merlon_h, t), STONE_CURB))
        for i in range(1, per_z - 1):
            boxes.append(_spec((cx + sgn * (in_x - t * 0.5), my, cz - in_z + md * (2 * i + 0.5)), (t, merlon_h, md), STONE_CURB))


def _emit_explorer_citadel_keep(boxes: list[BoxSpec], *, cx: float, cz: float, guild_id: str) -> None:
    """Explorer T5 great keep: a broad crenellated hall with a second tower on top and a beacon crown."""
    primary_rgb, trim_rgb, dark_rgb = _guild_palette(guild_id)
    kw, kd, hall_y = 3.40, 2.20, 5.20
    _emit_masonry_block(boxes, cx=cx, cz=cz, width=kw, depth=kd, y0=0.08, y1=hall_y, bottom_y=-1.0,
                        rows=8, cols_x=4, cols_z=3, seed_tag="keep")
    _emit_battlements(boxes, cx=cx, cz=cz, width=kw, depth=kd, y=hall_y, per_x=5, per_z=4)
    front = cz - kd * 0.5
    for ox in (-1.12, 1.12):
        boxes.append(_spec((cx + ox, 4.10, front - 0.055), (0.42, 0.92, 0.05), STONE_QUOIN))
        boxes.append(_spec((cx + ox, 4.10, front - 0.095), (0.24, 0.68, 0.04), LANTERN_GLOW, emissive=True))
    # Long guild banner down the keep front
    boxes.append(_spec((cx, 3.86, front - 0.07), (0.96, 1.86, 0.05), primary_rgb))
    boxes.append(_spec((cx, 4.84, front - 0.09), (1.10, 0.10, 0.11), dark_rgb))
    boxes.append(_spec((cx, 2.88, front - 0.07), (0.66, 0.10, 0.04), trim_rgb))
    _emit_guild_emblem_z(boxes, guild_id=guild_id, cx=cx, cy=3.96, z_face=front - 0.095, normal_sign=-1.0,
                         trim_rgb=trim_rgb, scale=1.8)
    # Upper tower and beacon
    tw, td, y0, y1 = 1.70, 1.20, hall_y + 0.22, 7.30
    _emit_masonry_block(boxes, cx=cx, cz=cz, width=tw, depth=td, y0=y0, y1=y1, bottom_y=y0 - 0.08,
                        rows=4, cols_x=2, cols_z=2, seed_tag="keep_up")
    boxes.append(_spec((cx, 6.45, cz - td * 0.5 - 0.055), (0.40, 0.76, 0.05), STONE_QUOIN))
    boxes.append(_spec((cx, 6.45, cz - td * 0.5 - 0.095), (0.22, 0.54, 0.04), LANTERN_GLOW, emissive=True))
    _emit_battlements(boxes, cx=cx, cz=cz, width=tw, depth=td, y=y1, per_x=3, per_z=3, merlon_h=0.38)
    boxes.append(_spec((cx, 7.70, cz), (0.50, 0.36, 0.50), STONE_BASE))
    boxes.append(_spec((cx, 7.95, cz), (0.72, 0.14, 0.72), IRON_DARK))
    boxes.append(_spec((cx, 8.24, cz), (0.46, 0.44, 0.46), FLAME_OUTER, emissive=True, fx_tag="flame_outer"))
    boxes.append(_spec((cx, 8.28, cz), (0.26, 0.60, 0.26), FLAME_CORE, emissive=True, fx_tag="flame_core"))


def _emit_monster_lookout_perch(boxes: list[BoxSpec], *, cx: float, cz: float) -> None:
    """Modular Monster T2+ Barbaric Lookout Perch & Hex Totem on West flank."""
    # Jagged crooked timber stilts (`y in [-0.28, 2.52]`)
    for sx in (-0.42, 0.42):
        for sz in (-0.38, 0.38):
            boxes.append(_spec((cx + sx, 1.12, cz + sz), (0.14, 2.80, 0.14), TIMBER_CHAR))
    # Crude lashed slat platform (`y in [1.92, 2.04]`)
    boxes.append(_spec((cx, 1.98, cz), (1.16, 0.12, 1.08), TIMBER_DARK))
    # Spiked bone-and-timber front breastwork + crimson war-rag
    for sx in (-0.40, 0.0, 0.40):
        boxes.append(_spec((cx + sx, 2.48, cz - 0.46), (0.12, 0.88, 0.12), TIMBER_MID))
        boxes.append(_spec((cx + sx, 2.98, cz - 0.46), (0.08, 0.12, 0.08), BONE_PALE))
    boxes.append(_spec((cx, 2.34, cz - 0.56), (0.62, 0.48, 0.04), RAIDER_CRIMSON))
    # Tall hex skull totem pole rising to `y ≈ 3.85`
    boxes.append(_spec((cx + 0.42, 3.12, cz + 0.38), (0.12, 1.20, 0.12), TIMBER_DARK))
    boxes.append(_spec((cx + 0.42, 3.84, cz + 0.38), (0.28, 0.24, 0.26), BONE_PALE))
    boxes.append(_spec((cx + 0.42, 3.84, cz + 0.22), (0.14, 0.08, 0.04), EMBER_BED, emissive=True))


def _emit_monster_beast_pen(boxes: list[BoxSpec], *, cx: float, cz: float) -> None:
    """Modular Monster T3+ Spiked Beast Pen & War-Horn Tower on East-North flank."""
    # Mud-and-charred floor pad
    boxes.append(_spec((cx, -0.06, cz), (1.56, 0.24, 1.36), STONE_CHAR))
    # Sharpened stake stockade walls (`y in [0.06, 1.56]`)
    for sx in (-0.66, -0.34, 0.0, 0.34, 0.66):
        boxes.append(_spec((cx + sx, 0.82, cz + 0.58), (0.13, 1.52, 0.13), TIMBER_CHAR))
    for sz in (-0.42, 0.0, 0.42):
        boxes.append(_spec((cx - 0.66, 0.78, cz + sz), (0.13, 1.44, 0.13), TIMBER_DARK))
        boxes.append(_spec((cx + 0.66, 0.78, cz + sz), (0.13, 1.44, 0.13), TIMBER_DARK))
    # Iron cage bars across front + bone trophy rack
    for sx in (-0.44, -0.14, 0.14, 0.44):
        boxes.append(_spec((cx + sx, 0.74, cz - 0.58), (0.07, 1.36, 0.07), IRON_DARK))
    boxes.append(_spec((cx, 1.46, cz - 0.58), (1.38, 0.10, 0.12), TIMBER_MID))
    # Tall bone War-Horn pole on rear corner (`y up to 3.60`)
    boxes.append(_spec((cx + 0.56, 2.38, cz + 0.48), (0.14, 1.64, 0.14), TIMBER_CHAR))
    boxes.append(_spec((cx + 0.38, 3.06, cz + 0.48), (0.44, 0.18, 0.18), BONE_AGED, rot=(0.0, 0.0, 18.0)))
    boxes.append(_spec((cx + 0.56, 3.30, cz + 0.48), (0.24, 0.20, 0.24), RAIDER_CRIMSON))


def _emit_monster_blood_altar(boxes: list[BoxSpec], *, cx: float, cz: float) -> None:
    """Modular Monster T4+ Blood Forge & Shaman Altar with glowing hex braziers."""
    # Stepped obsidian-charred dais
    boxes.append(_spec((cx, 0.02, cz), (1.22, 0.36, 1.06), SOOT_BLACK))
    boxes.append(_spec((cx, 0.30, cz), (0.94, 0.20, 0.80), STONE_CHAR))
    # Blood-iron altar slab & glowing crimson rune core
    boxes.append(_spec((cx, 0.74, cz), (0.64, 0.68, 0.48), IRON_DARK))
    boxes.append(_spec((cx, 1.14, cz), (0.76, 0.12, 0.58), IRON_MID))
    boxes.append(_spec((cx, 1.24, cz), (0.42, 0.08, 0.32), EMBER_BED, emissive=True, fx_tag="ember"))
    # Twin horned ritual pillars with burning shaman flames
    for sx in (-0.48, 0.48):
        boxes.append(_spec((cx + sx, 1.08, cz + 0.28), (0.16, 1.36, 0.16), STONE_CHAR))
        boxes.append(_spec((cx + sx, 1.88, cz + 0.28), (0.20, 0.24, 0.20), FLAME_OUTER, emissive=True, fx_tag="flame_outer"))
        boxes.append(_spec((cx + sx, 1.90, cz + 0.28), (0.11, 0.14, 0.11), FLAME_CORE, emissive=True, fx_tag="flame_core"))


def _emit_monster_dread_bastion(boxes: list[BoxSpec], *, cx: float, cz: float) -> None:
    """Monster T5 dread bastion: a looming block of charred stone with iron ribs, bone spikes and a fire crown."""
    kw, kd, top = 3.40, 2.20, 5.30
    boxes.append(_spec((cx, (top - 1.0) * 0.5, cz), (kw, top + 1.0, kd), STONE_CHAR))
    for ox in (-1.46, -0.52, 0.52, 1.46):
        for sgn in (-1.0, 1.0):
            boxes.append(_spec((cx + ox, 2.50, cz + sgn * (kd * 0.5 + 0.08)), (0.26, 5.20, 0.16), IRON_DARK))
    front = cz - kd * 0.5
    for ox in (-0.99, 0.99):
        boxes.append(_spec((cx + ox, 4.20, front - 0.04), (0.46, 0.56, 0.08), EMBER_BED, emissive=True))
    boxes.append(_spec((cx, 3.50, front - 0.05), (0.72, 2.20, 0.05), RAIDER_CRIMSON))
    boxes.append(_spec((cx, 3.96, front - 0.10), (0.42, 0.42, 0.05), BONE_PALE))
    boxes.append(_spec((cx, top + 0.15, cz), (kw + 0.36, 0.30, kd + 0.36), IRON_DARK))
    for sx in (-1.62, -0.54, 0.54, 1.62):
        for sz in (-1.02, 1.02):
            h = 1.10 if abs(sx) > 1.0 else 0.70
            boxes.append(_spec((cx + sx, top + 0.30 + h * 0.5, cz + sz), (0.26, h, 0.24), IRON_MID))
            boxes.append(_spec((cx + sx, top + 0.46 + h, cz + sz), (0.14, 0.32, 0.14), BONE_PALE))
    boxes.append(_spec((cx, top + 0.95, cz), (1.30, 1.30, 1.00), SOOT_BLACK))
    boxes.append(_spec((cx, top + 1.68, cz), (1.46, 0.16, 1.16), IRON_DARK))
    boxes.append(_spec((cx, top + 2.06, cz), (0.70, 0.60, 0.70), FLAME_OUTER, emissive=True, fx_tag="flame_outer"))
    boxes.append(_spec((cx, top + 2.12, cz), (0.40, 0.80, 0.40), FLAME_CORE, emissive=True, fx_tag="flame_core"))


# --- Fort enclosure: walls, gate and towers (`core.frontier_outposts_site.fort_enclosure`) -----------------
GroundFn = Callable[[float, float], float]  # local (x, z) -> ground height relative to the fort's floor


def _flat_ground(_lx: float, _lz: float) -> float:
    return 0.0


def _raised(boxes: list[BoxSpec], part: list[BoxSpec], dy: float) -> None:
    """Append `part` lifted by `dy`."""
    boxes.extend(((p[0], p[1] + dy, p[2]), sc, rgb, rot, em, tag) for p, sc, rgb, rot, em, tag in part)


def placed(part: list[BoxSpec], x: float, y: float, z: float, scale: float = 1.0, yaw: float = 0.0) -> list[BoxSpec]:
    """`part`, modelled round the origin, scaled, turned by `yaw` and moved to `(x, y, z)`."""
    s, c = math.sin(math.radians(yaw)), math.cos(math.radians(yaw))
    out: list[BoxSpec] = []
    for (px, py, pz), (sx, sy, sz), rgb, (rx, ry, rz), em, tag in part:
        px, py, pz = px * scale, py * scale, pz * scale
        out.append(((x + px * c + pz * s, y + py, z - px * s + pz * c), (sx * scale, sy * scale, sz * scale), rgb,
                    (rx, ry + yaw, rz), em, tag))
    return out


def _tower_ground(ground: GroundFn, x: float, z: float, half: float, pick: Callable[..., float] = max) -> float:
    """Highest (or, with `pick=min`, lowest) ground under a square footprint."""
    return pick(ground(x + ox, z + oz) for ox in (-half, 0.0, half) for oz in (-half, 0.0, half))


def _clear_span(run: WallRun, enc: FortEnclosure) -> tuple[float, float]:
    """The part of `run` between tower faces; without corner towers, side walls stop short of the front and back."""
    a, b = run.a, run.b
    towers = [(x, z, enc.corner_half) for x, z in enc.corner_towers] + [(x, z, enc.gate_half) for x, z in enc.gate_towers]
    for x, z, half in towers:
        along, across = (x, z) if run.axis == "x" else (z, x)
        if abs(across - run.at) < 0.01:
            if along - half - 0.01 <= a <= along + half:
                a = along + half
            if along - half <= b <= along + half + 0.01:
                b = along - half
    if run.axis == "z" and not enc.corner_towers:
        if a == WALL_SOUTH_Z:
            a += 0.26
        if b == WALL_NORTH_Z:
            b -= 0.26
    return a, b


def _emit_palisade_run(boxes: list[BoxSpec], run: WallRun, enc: FortEnclosure, ground: GroundFn) -> None:
    """Row of pointed logs, each standing on its own bit of ground, tied by rails on the inside."""
    height = {1: 1.25, 2: 1.85, 3: 2.15, 4: 2.60}[enc.level]
    a, b = _clear_span(run, enc)
    n = max(2, round((b - a) / 0.36))
    pitch = (b - a) / n
    wood = (TIMBER_CHAR, TIMBER_DARK) if enc.hostile else (TIMBER_DARK, TIMBER_MID, TIMBER_WARM)

    def put(along: float, across: float, y: float, s_along: float, h: float, s_across: float, rgb) -> None:
        if run.axis == "x":
            boxes.append(_spec((along, y, run.at + across), (s_along, h, s_across), rgb))
        else:
            boxes.append(_spec((run.at + across, y, along), (s_across, h, s_along), rgb))

    for i in range(n):
        t = a + (i + 0.5) * pitch
        g = ground(t, run.at) if run.axis == "x" else ground(run.at, t)
        hv = _crc(f"pal|{run.axis}|{run.at}|{run.a}|{i}")
        h = height + (hv % 5) * (0.11 if enc.hostile else 0.035)
        w = pitch - 0.03 - (hv >> 4) % 3 * 0.012
        depth = 0.24 + (hv >> 7) % 3 * 0.014
        put(t, 0.0, g + (h - 0.6) * 0.5, w, h + 0.6, depth, wood[(hv >> 9) % len(wood)])
        tip = BONE_AGED if enc.hostile and hv % 3 == 0 else TIMBER_PALE
        put(t, 0.0, g + h + 0.07, w * 0.55, 0.14, 0.13, tip)
        # Rails step along with the logs so they follow a slope
        for ry, rgb in ((0.38, TIMBER_DARK), (0.74, IRON_DARK if enc.hostile else TIMBER_DARK)):
            put(t, -run.outward * 0.18, g + height * ry, pitch - 0.05, 0.13, 0.09, rgb)
        if enc.level >= 3 and not enc.hostile:
            put(t, 0.0, g - 0.12, pitch, 0.84, 0.40, STONE_BASE if i % 2 else STONE_CURB)


def _emit_stone_run(boxes: list[BoxSpec], run: WallRun, enc: FortEnclosure, ground: GroundFn) -> None:
    """Crenellated curtain wall in short lengths that step with the ground."""
    a, b = _clear_span(run, enc)
    n = max(1, round((b - a) / 2.0))
    seg = (b - a) / n
    thick, wall_h = enc.half_thick * 2.0, 2.30
    for i in range(n):
        t = a + (i + 0.5) * seg
        spots = [t - seg * 0.5, t, t + seg * 0.5]
        under = [ground(q, run.at) if run.axis == "x" else ground(run.at, q) for q in spots]
        g, low = max(under), min(under)
        top = g + wall_h
        tag = f"cw|{run.axis}|{run.at}|{run.a}|{i}"
        if run.axis == "x":
            boxes.append(_spec((t, (low - 0.9 + top) * 0.5, run.at), (seg, top - low + 0.9, thick), MORTAR_DARK))
            boxes.append(_spec((t, top + 0.08, run.at), (seg, 0.16, thick + 0.20), STONE_QUOIN))
        else:
            boxes.append(_spec((run.at, (low - 0.9 + top) * 0.5, t), (thick, top - low + 0.9, seg), MORTAR_DARK))
            boxes.append(_spec((run.at, top + 0.08, t), (thick + 0.20, 0.16, seg), STONE_QUOIN))
        for sgn in (-1.0, 1.0):
            face = run.at + sgn * thick * 0.5
            kw = dict(normal_sign=sgn, y0=low - 0.06, y1=top, rows=4, cols=3, inset_even=0.056, inset_odd=0.056,
                      seed_tag=f"{tag}|{int(sgn)}")
            if run.axis == "x":
                _emit_ashlar_wall_z(boxes, cx=t, z_outer=face, width=seg, **kw)
            else:
                _emit_ashlar_wall_x(boxes, x_outer=face, cz=t, depth=seg, **kw)
        m = max(1, round(seg / 0.95))
        out = run.at + run.outward * (thick * 0.5 - 0.04)
        for k in range(m):
            mt = t - seg * 0.5 + (k + 0.5) * seg / m
            pos, sc = ((mt, top + 0.38, out), (0.52, 0.44, 0.24)) if run.axis == "x" else ((out, top + 0.38, mt), (0.24, 0.44, 0.52))
            boxes.append(_spec(pos, sc, STONE_CURB))


def _emit_stone_tower(
    boxes: list[BoxSpec], *, x: float, z: float, half: float, height: float, g: float, low: float, guild_id: str, gate: bool,
    tag: str,
) -> None:
    """Square crenellated tower: gate towers carry a guild shield and fire bowl, corner towers a flag.

    `g` is the highest ground under it and `low` the lowest, so the dressed stone reaches the soil on a slope.
    """
    primary_rgb, trim_rgb, dark_rgb = _guild_palette(guild_id)
    w, top = half * 2.0, g + height
    _emit_masonry_block(boxes, cx=x, cz=z, width=w, depth=w, y0=low - 0.10, y1=top, bottom_y=low - 0.9,
                        rows=6, cols_x=3, cols_z=3, seed_tag=tag)
    _emit_battlements(boxes, cx=x, cz=z, width=w, depth=w, y=top, per_x=3, per_z=3)
    # Arrow slits on all four sides
    for sgn in (-1.0, 1.0):
        off, sy = half + 0.05, top - 0.72
        boxes.append(_spec((x, sy, z + sgn * off), (0.15, 0.62, 0.03), SOOT_BLACK))
        boxes.append(_spec((x + sgn * off, sy, z), (0.03, 0.62, 0.15), SOOT_BLACK))
    if gate:
        face = z - half - 0.075
        boxes.append(_spec((x, g + 1.62, face), (0.70, 0.84, 0.05), primary_rgb))
        _emit_guild_emblem_z(boxes, guild_id=guild_id, cx=x, cy=g + 1.62, z_face=face - 0.025, normal_sign=-1.0,
                             trim_rgb=trim_rgb, scale=1.2)
        boxes.append(_spec((x, top + 0.42, z), (0.26, 0.40, 0.26), IRON_MID))
        boxes.append(_spec((x, top + 0.68, z), (0.58, 0.12, 0.58), IRON_DARK))
        boxes.append(_spec((x, top + 0.90, z), (0.36, 0.32, 0.36), FLAME_OUTER, emissive=True, fx_tag="flame_outer"))
        boxes.append(_spec((x, top + 0.94, z), (0.20, 0.44, 0.20), FLAME_CORE, emissive=True, fx_tag="flame_core"))
        return
    boxes.append(_spec((x, top + 1.32, z), (0.10, 2.20, 0.10), TIMBER_DARK))
    boxes.append(_spec((x, top + 2.48, z), (0.16, 0.12, 0.16), BRASS_GOLD))
    boxes.append(_spec((x + 0.47, top + 2.06, z), (0.84, 0.50, 0.04), primary_rgb))
    boxes.append(_spec((x + 1.00, top + 2.06, z), (0.22, 0.26, 0.03), dark_rgb))


def _emit_dread_tower(boxes: list[BoxSpec], *, x: float, z: float, half: float, height: float, g: float, gate: bool) -> None:
    """Charred raider tower with iron corner ribs, bone spikes and a fire pit (gate) or skull standard (corner)."""
    w, top = half * 2.0, g + height
    boxes.append(_spec((x, (g - 1.3 + top) * 0.5, z), (w, height + 1.3, w), STONE_CHAR))
    boxes.append(_spec((x, top + 0.12, z), (w + 0.26, 0.24, w + 0.26), IRON_DARK))
    for sx in (-1.0, 1.0):
        for sz in (-1.0, 1.0):
            cx, cz = x + sx * (half - 0.06), z + sz * (half - 0.06)
            boxes.append(_spec((cx, g + height * 0.5 - 0.4, cz), (0.24, height + 0.7, 0.24), IRON_MID))
            boxes.append(_spec((cx, top + 0.59, cz), (0.22, 0.70, 0.22), TIMBER_CHAR))
            boxes.append(_spec((cx, top + 1.07, cz), (0.12, 0.26, 0.12), BONE_PALE))
    boxes.append(_spec((x, top - 0.80, z - half - 0.04), (0.44, 0.30, 0.08), EMBER_BED, emissive=True))
    if gate:
        boxes.append(_spec((x, g + 1.30, z - half - 0.05), (0.62, 1.24, 0.05), RAIDER_CRIMSON))
        boxes.append(_spec((x, g + 1.46, z - half - 0.10), (0.34, 0.34, 0.05), BONE_PALE))
        boxes.append(_spec((x, top + 0.50, z), (0.60, 0.52, 0.60), FLAME_OUTER, emissive=True, fx_tag="flame_outer"))
        boxes.append(_spec((x, top + 0.56, z), (0.34, 0.66, 0.34), FLAME_CORE, emissive=True, fx_tag="flame_core"))
        return
    boxes.append(_spec((x, top + 1.24, z), (0.12, 2.00, 0.12), TIMBER_DARK))
    boxes.append(_spec((x, top + 2.38, z), (0.36, 0.30, 0.34), BONE_PALE))
    boxes.append(_spec((x + 0.40, top + 1.70, z), (0.68, 0.62, 0.04), RAIDER_CRIMSON))


def _emit_timber_gate(boxes: list[BoxSpec], enc: FortEnclosure, ground: GroundFn, guild_id: str) -> None:
    """Heavy gateposts with a crossbeam for the plain palisade."""
    primary_rgb, trim_rgb, _ = _guild_palette(guild_id)
    post_h = 2.90
    w = enc.gate_half * 2.0
    z = WALL_SOUTH_Z
    g = max(_tower_ground(ground, x, tz, enc.gate_half) for x, tz in enc.gate_towers)
    for x, _tz in enc.gate_towers:
        boxes.append(_spec((x, g + (post_h - 0.9) * 0.5, z), (w, post_h + 0.9, w), TIMBER_CHAR if enc.hostile else TIMBER_DARK))
        boxes.append(_spec((x, g + 0.80, z), (w + 0.10, 0.14, w + 0.10), IRON_DARK))
        boxes.append(_spec((x, g + post_h + 0.12, z), (w * 0.6, 0.24, w * 0.6), BONE_PALE if enc.hostile else BRASS))
    beam = 2.0 * (GATE_HALF_W + w) + 0.5
    boxes.append(_spec((0.0, g + post_h - 0.34, z), (beam, 0.28, w * 0.72), TIMBER_DARK if enc.hostile else TIMBER_MID))
    boxes.append(_spec((0.0, g + post_h - 0.34, z - w * 0.36 - 0.05), (0.66, 0.60, 0.06), RAIDER_CRIMSON if enc.hostile else primary_rgb))
    if enc.hostile:
        boxes.append(_spec((0.0, g + post_h - 0.32, z - w * 0.36 - 0.11), (0.34, 0.32, 0.06), BONE_PALE))
    else:
        _emit_guild_emblem_z(boxes, guild_id=guild_id, cx=0.0, cy=g + post_h - 0.34, z_face=z - w * 0.36 - 0.08,
                             normal_sign=-1.0, trim_rgb=trim_rgb, scale=0.95)


def _emit_gate_pier(boxes: list[BoxSpec], enc: FortEnclosure, ground: GroundFn, x: float, z: float, tag: str) -> None:
    """Stone pier carrying one side of the T4 arch."""
    g, low = _tower_ground(ground, x, z, enc.gate_half), _tower_ground(ground, x, z, enc.gate_half, min)
    w, top = enc.gate_half * 2.0, g + 3.20
    if enc.hostile:
        boxes.append(_spec((x, (low - 0.9 + top) * 0.5, z), (w, top - low + 0.9, w), STONE_CHAR))
        boxes.append(_spec((x, g + 1.05, z), (w + 0.10, 0.16, w + 0.10), IRON_DARK))
    else:
        _emit_masonry_block(boxes, cx=x, cz=z, width=w, depth=w, y0=low - 0.10, y1=top, bottom_y=low - 0.9,
                            rows=6, cols_x=1, cols_z=1, seed_tag=tag)
    boxes.append(_spec((x, top + 0.09, z), (w + 0.22, 0.18, w + 0.22), IRON_DARK if enc.hostile else STONE_QUOIN))
    for sx in (-1.0, 1.0):
        for sz in (-1.0, 1.0):
            boxes.append(_spec((x + sx * 0.34, top + 0.35, z + sz * 0.34), (0.26, 0.34, 0.26), BONE_AGED if enc.hostile else STONE_CURB))


def _emit_castle_gate(boxes: list[BoxSpec], enc: FortEnclosure, ground: GroundFn, guild_id: str) -> None:
    """Castle gateway between the gate towers: stone arch, raised portcullis, studded doors standing open, and at
    the top tier a lowered drawbridge on chains."""
    primary_rgb, trim_rgb, _ = _guild_palette(guild_id)
    z = WALL_SOUTH_Z
    g = max(_tower_ground(ground, x, tz, enc.gate_half) for x, tz in enc.gate_towers)
    span = 2.0 * GATE_HALF_W + 0.12
    if enc.hostile:
        body, trim, ring = STONE_CHAR, IRON_DARK, (IRON_MID, STONE_CHAR)
    else:
        body, trim, ring = STONE_BASE, STONE_QUOIN, (STONE_QUOIN, STONE_CURB)
    # Kept low and without merlons: seen from behind the gate, anything taller covers the player in the yard.
    boxes.append(_spec((0.0, g + 2.86, z), (span, 0.36, 0.78), body))
    boxes.append(_spec((0.0, g + 3.09, z), (span, 0.10, 0.96), trim))

    # Arch: masonry filled in above the curve, then a ring of wedge stones on both faces
    spring, rise, n = 1.80, 0.86, 10
    col = GATE_HALF_W / n
    for k in range(1, n):
        x = (k + 0.5) * col
        under = g + spring + rise * math.sqrt(1.0 - ((k + 0.5) / n) ** 2)
        for sgn in (-1.0, 1.0):
            boxes.append(_spec((sgn * x, (under + g + 2.70) * 0.5, z), (col, g + 2.70 - under, 0.74), body))
    stones = 11
    for k in range(stones):
        ang = math.pi * (k + 0.5) / stones
        x, y = (GATE_HALF_W - 0.10) * math.cos(ang), g + spring + (rise + 0.06) * math.sin(ang)
        # The outward direction of the ellipse at this stone
        tilt = math.degrees(math.atan2(math.sin(ang) / rise, math.cos(ang) / GATE_HALF_W))
        keystone = k == stones // 2
        for sgn in (-1.0, 1.0):
            size = (0.44, 0.40, 0.14) if keystone else (0.30, 0.46, 0.10 + (k % 2) * 0.02)
            boxes.append(_spec((x, y, z + sgn * 0.42), size, ring[k % 2], rot=(0.0, 0.0, -tilt)))
    face = z - 0.49
    if enc.hostile:
        boxes.append(_spec((0.0, g + 2.76, face - 0.05), (0.36, 0.34, 0.10), BONE_PALE))
        for sx in (-0.08, 0.08):
            boxes.append(_spec((sx, g + 2.79, face - 0.11), (0.08, 0.08, 0.03), EMBER_BED, emissive=True))
    else:
        boxes.append(_spec((0.0, g + 2.74, face - 0.03), (0.42, 0.46, 0.05), primary_rgb))
        _emit_guild_emblem_z(boxes, guild_id=guild_id, cx=0.0, cy=g + 2.74, z_face=face - 0.055, normal_sign=-1.0,
                             trim_rgb=trim_rgb, scale=0.9)

    # Portcullis hauled up into the arch, its spikes still showing
    iron = IRON_DARK
    for i in range(-5, 6):
        x = i * 0.29
        boxes.append(_spec((x, g + 2.41, z), (0.08, 0.54, 0.08), iron))
        boxes.append(_spec((x, g + 2.09, z), (0.045, 0.10, 0.045), BONE_AGED if enc.hostile else STEEL_BRIGHT))
    for ry, half_w in ((2.24, 1.56), (2.50, 1.40)):
        boxes.append(_spec((0.0, g + ry, z), (half_w * 2.0, 0.07, 0.11), IRON_MID))

    # Two studded doors folded back against the passage
    leaf = TIMBER_CHAR if enc.hostile else TIMBER_WARM
    lz = z + enc.gate_half + 0.68
    for sgn in (-1.0, 1.0):
        x = sgn * (GATE_HALF_W - 0.08)
        boxes.append(_spec((x, g + 1.20, lz), (0.13, 2.26, 1.24), leaf))
        for ry in (0.45, 1.15, 1.85):
            boxes.append(_spec((x, g + ry, lz), (0.19, 0.13, 1.16), iron))
            for oz in (-0.42, 0.0, 0.42):
                boxes.append(_spec((x, g + ry, lz + oz), (0.25, 0.07, 0.07), IRON_MID))

    # Torches either side of the arch
    for sgn in (-1.0, 1.0):
        tx, tz = sgn * (GATE_HALF_W + min(0.26, enc.gate_half)), z - enc.gate_half
        boxes.append(_spec((tx, g + 1.86, tz - 0.13), (0.09, 0.30, 0.09), IRON_MID))
        boxes.append(_spec((tx, g + 2.10, tz - 0.13), (0.15, 0.20, 0.15), FLAME_OUTER, emissive=True))
        boxes.append(_spec((tx, g + 2.24, tz - 0.13), (0.08, 0.12, 0.08), FLAME_CORE, emissive=True))
    if enc.level == 4:
        _emit_drawbridge(boxes, enc, ground, g)


def _emit_drawbridge(boxes: list[BoxSpec], enc: FortEnclosure, ground: GroundFn, g: float) -> None:
    """Planked bridge let down in front of the gate, hung on two chains from the gate towers."""
    wood = (TIMBER_CHAR, TIMBER_DARK) if enc.hostile else (TIMBER_WARM, TIMBER_MID, TIMBER_PALE)
    near = WALL_SOUTH_Z - enc.gate_half - 0.02
    planks, pitch, half_w = 9, 0.29, 1.62
    top = g
    for k in range(planks):
        pz = near - (k + 0.5) * pitch
        top = max(ground(x, pz + oz) for x in (-half_w, 0.0, half_w) for oz in (-0.15, 0.15)) + 0.07
        hv = _crc(f"bridge|{k}")
        boxes.append(_spec((0.0, top - 0.10, pz), (half_w * 2.0 - 0.03 * (hv % 3), 0.20 + 0.012 * (k % 2), pitch - 0.03), wood[hv % len(wood)]))
        for sgn in (-1.0, 1.0):  # iron edging, stepping with the planks
            boxes.append(_spec((sgn * (half_w - 0.16), top - 0.04, pz), (0.13, 0.15, pitch), IRON_DARK))
    end_z = near - (planks - 0.5) * pitch
    links = 15
    for sgn in (-1.0, 1.0):
        x = sgn * (half_w + 0.02)
        boxes.append(_spec((x, top + 0.10, end_z), (0.16, 0.16, 0.16), IRON_MID))
        x1 = sgn * (GATE_HALF_W + 0.16)
        for k in range(links):
            t = (k + 1) / (links + 1)
            sag = 0.22 * math.sin(math.pi * t)
            pos = (x + (x1 - x) * t, top + 0.16 + (g + 2.62 - top - 0.16) * t - sag, end_z + (near + 0.02 - end_z) * t)
            boxes.append(_spec(pos, (0.05, 0.15, 0.11) if k % 2 else (0.10, 0.13, 0.06), IRON_MID if k % 2 else IRON_DARK))
        boxes.append(_spec((x1, g + 2.62, near - 0.04), (0.18, 0.18, 0.12), IRON_DARK))


def _emit_side_gate(boxes: list[BoxSpec], enc: FortEnclosure, ground: GroundFn, x: float, outward: float) -> None:
    """Shut double gate in a side wall: two posts, a crossbeam, iron-strapped leaves and a bar across the inside."""
    stone = enc.level == 4 and not enc.hostile
    z, half = SIDE_GATE_Z, SIDE_GATE_HALF_W
    spots = [ground(x, z + oz) for oz in (-half - 0.4, -half, 0.0, half, half + 0.4)]
    g, low = max(spots), min(spots)
    door_h = {2: 1.75, 3: 2.05, 4: 2.30}[enc.level]
    post_h = door_h + 0.62
    across = 1.06 if stone else 0.52
    if enc.hostile:
        post, cap, leaf = TIMBER_CHAR, BONE_PALE, TIMBER_DARK
    else:
        post, cap, leaf = (STONE_QUOIN, STONE_CURB, TIMBER_WARM) if stone else (TIMBER_DARK, BRASS, TIMBER_WARM)
    for sgn in (-1.0, 1.0):
        pz = z + sgn * (half + 0.08)
        boxes.append(_spec((x, (low - 0.8 + g + post_h) * 0.5, pz), (across, g + post_h - low + 0.8, 0.66), post))
        boxes.append(_spec((x, g + post_h + 0.10, pz), (across * 0.7, 0.20, 0.44), cap))
    inner = 2.0 * (half - 0.25)
    boxes.append(_spec((x, g + door_h + 0.22, z), (across * 0.62, 0.30, inner + 0.10), IRON_DARK if enc.hostile else TIMBER_DARK))
    leaf_w = inner * 0.5 - 0.02
    for sgn in (-1.0, 1.0):
        lz = z + sgn * inner * 0.25
        boxes.append(_spec((x, (low - 0.3 + g + door_h) * 0.5, lz), (0.15, g + door_h - low + 0.3, leaf_w), leaf))
        for ry in (0.20, 0.80):
            boxes.append(_spec((x, g + door_h * ry, lz), (0.21, 0.12, leaf_w - 0.05), IRON_DARK if not enc.hostile else IRON_MID))
        boxes.append(_spec((x + outward * 0.13, g + door_h * 0.5, z + sgn * 0.13), (0.07, 0.16, 0.07), IRON_MID))
    boxes.append(_spec((x - outward * 0.15, g + door_h * 0.5, z), (0.12, 0.16, inner - 0.12), TIMBER_PALE))


def _emit_courtyard_path(boxes: list[BoxSpec], ground: GroundFn, hostile: bool) -> None:
    """Worn slabs from the gate into the yard, each laid to the ground beneath it."""
    tones = _four_tones(STONE_CHAR if hostile else STONE_BASE)
    for row in range(6):
        for col in (-1, 0, 1):
            hv = _crc(f"yard|{row}|{col}")
            x, z = col * 0.92 + (0.2 if row % 2 else -0.2), WALL_SOUTH_Z - 0.5 + row * 0.78
            sx, sz = 0.80 - (hv % 3) * 0.05, 0.66 - (hv >> 3) % 3 * 0.05
            g = max(ground(x + ox * sx, z + oz * sz) for ox in (-0.5, 0.0, 0.5) for oz in (-0.5, 0.0, 0.5))
            boxes.append(_spec((x, g - 0.12, z), (sx, 0.30 + (hv >> 6) % 3 * 0.012, sz), tones[hv % 4]))


def _emit_enclosure(boxes: list[BoxSpec], enc: FortEnclosure, guild_id: str, ground: GroundFn) -> None:
    """Build the walls, towers and gate described by `enc`."""
    stone = enc.level == 4
    for run in enc.runs:
        (_emit_stone_run if stone and not enc.hostile else _emit_palisade_run)(boxes, run, enc, ground)
    for i, (x, z) in enumerate(enc.corner_towers):
        g = _tower_ground(ground, x, z, enc.corner_half)
        if stone and enc.hostile:
            _emit_dread_tower(boxes, x=x, z=z, half=enc.corner_half, height=3.90, g=g, gate=False)
        elif stone:
            _emit_stone_tower(boxes, x=x, z=z, half=enc.corner_half, height=3.90, g=g,
                              low=_tower_ground(ground, x, z, enc.corner_half, min), guild_id=guild_id, gate=False,
                              tag=f"ct{i}")
        else:
            part: list[BoxSpec] = []
            if enc.hostile:
                _emit_monster_lookout_perch(part, cx=x, cz=z)
            else:
                _emit_explorer_east_watchtower(part, cx=x, cz=z, guild_id=guild_id)
            _raised(boxes, part, g)
    if stone:
        for i, (x, z) in enumerate(enc.gate_towers):
            g = _tower_ground(ground, x, z, enc.gate_half)
            if enc.hostile:
                _emit_dread_tower(boxes, x=x, z=z, half=enc.gate_half, height=3.20, g=g, gate=True)
            else:
                _emit_stone_tower(boxes, x=x, z=z, half=enc.gate_half, height=3.20, g=g,
                                  low=_tower_ground(ground, x, z, enc.gate_half, min), guild_id=guild_id, gate=True,
                                  tag=f"gt{i}")
        _emit_castle_gate(boxes, enc, ground, guild_id)
    elif enc.level == 3:
        for i, (x, z) in enumerate(enc.gate_towers):
            _emit_gate_pier(boxes, enc, ground, x, z, f"gp{i}")
        _emit_castle_gate(boxes, enc, ground, guild_id)
    elif enc.gate_towers:
        _emit_timber_gate(boxes, enc, ground, guild_id)
    for x, outward in enc.side_gates:
        _emit_side_gate(boxes, enc, ground, x, outward)
    if enc.level >= 3:
        _emit_courtyard_path(boxes, ground, enc.hostile)


def outpost_stage_boxes(
    stage: str, sponsor_guild: str = "", tier: int = 1, ground: GroundFn = _flat_ground,
    plots: tuple[PlotView, ...] = (),
) -> list[BoxSpec]:
    """Build pure `BoxSpec` list for `(stage, sponsor_guild, tier)` — used by both Ursina and headless audits.
    `plots` adds the works raised against the walls (`world/fort_works_visuals.py`).

    `ground` lets the walls follow sloping land; the buildings inside stand on the fort's flat floor.
    """
    if stage == "none":                      # bare ground (the Crown's beachhead before there is one)
        return []
    boxes = _stage_core_boxes(stage, sponsor_guild, tier)
    enclosure = fort_enclosure(stage, tier)
    if enclosure is not None:
        _emit_enclosure(boxes, enclosure, sponsor_guild or "wayfarers", ground)
    if plots:
        from world.fort_works_visuals import works_boxes

        boxes.extend(works_boxes(plots, ground))
    return boxes


def _stage_core_boxes(stage: str, sponsor_guild: str, tier: int) -> list[BoxSpec]:
    """The buildings inside the walls."""
    t = max(1, min(5, int(tier)))
    if stage == "raider_camp":
        boxes = raider_camp_boxes()
        if t >= 2:
            _emit_monster_lookout_perch(boxes, cx=-2.85, cz=1.45)
        if t >= 3:
            _emit_monster_beast_pen(boxes, cx=2.55, cz=2.25)
        if t >= 4:
            _emit_monster_blood_altar(boxes, cx=-2.95, cz=-0.30)
        if t >= 5:
            _emit_monster_dread_bastion(boxes, cx=-0.45, cz=4.15)
        return boxes
    if stage == "bivouac":
        return bivouac_boxes()
    if stage == "waystation":
        guild = sponsor_guild or "wayfarers"
        boxes = waystation_boxes(guild)
        if t >= 3:
            _emit_explorer_east_watchtower(boxes, cx=2.35, cz=2.55, guild_id=guild)
        return boxes
    if stage == "thriving_post":
        guild = sponsor_guild or "wayfarers"
        boxes = thriving_post_boxes(guild)
        if t >= 4:
            _emit_explorer_east_watchtower(boxes, cx=2.35, cz=2.55, guild_id=guild)
            _emit_explorer_barracks_forge(boxes, cx=-3.35, cz=2.35, guild_id=guild)
        if t >= 5:
            _emit_explorer_citadel_keep(boxes, cx=-0.62, cz=4.15, guild_id=guild)
        return boxes
    if stage == "sacked":
        return sacked_boxes(sponsor_guild)
    return bivouac_boxes()


def site_ground_y(site: OutpostSiteSpec, height_fn: Any) -> float:
    """Sample ground across the structural core so plinths sit solidly without floating or burying."""
    samples = [
        float(height_fn(site.x + dx, site.z + dz))
        for dx in (-2.2, 0.0, 2.2)
        for dz in (-2.0, 0.0, 2.0)
    ]
    # Blend toward upper-mid ground; sunk plinths reach `-0.38u` below `gy` so low corners never gap!
    return max(samples) - 0.06


class FrontierOutpostsVisual:
    """Live batched Ursina structures for the Frontier Outposts and their fields (`0` PointLights)."""

    def __init__(self, parent: Any, height_fn: Any, fields: Mapping[str, tuple[Any, ...]] | None = None,
                 sites: Sequence[OutpostSiteSpec] = OUTPOST_SITES) -> None:
        from ursina import Entity

        self._parent = parent
        self._height_fn = height_fn
        self._fields = dict(fields or {})       # `WorldData.fort_fields`; each is built when the player first comes near
        self._roots: dict[str, Any] = {}
        # Children of a site root: the fort itself, and its plots, so a new building phase leaves the fort's mesh alone.
        self._parts: dict[tuple[str, str], Any] = {}
        self._sites: dict[str, OutpostSiteSpec] = {s.site_id: s for s in sites}
        self._active_keys: dict[str, tuple[str, str, int, tuple[PlotView, ...]]] = {}
        self._in_range: dict[str, bool] = {s.site_id: True for s in sites}
        self._fx_nodes: dict[
            str, list[tuple[Any, str, tuple[float, float, float], tuple[float, float, float], tuple[int, int, int]]]
        ] = {}

        for site in sites:
            gy = site_ground_y(site, height_fn)
            root = Entity(parent=parent, position=(site.x, gy, site.z), rotation_y=site.rot_deg, enabled=True)
            self._roots[site.site_id] = root
            self._fx_nodes[site.site_id] = []

    def _clear_part(self, site_id: str, part: str) -> None:
        from world.mesh_utils import _bulk_destroy_subtree_entities

        old = self._parts.pop((site_id, part), None)
        if old is None:
            return
        gone = {id(ch) for ch in getattr(old, "children", ()) or ()}
        self._fx_nodes[site_id] = [fx for fx in self._fx_nodes[site_id] if id(fx[0]) not in gone]
        old.enabled = False
        _bulk_destroy_subtree_entities([old], recursive=True)

    def _ground_fn(self, site_id: str) -> GroundFn:
        site, floor_y = self._sites[site_id], float(self._roots[site_id].y)
        return lambda lx, lz: float(self._height_fn(*local_to_world(site, lx, lz))) - floor_y

    def _build_part(self, site_id: str, part: str, boxes: list[BoxSpec]) -> None:
        """Replace one part ("fort", "plots", "wood" or "ore") of a site's hierarchy."""
        self._clear_part(site_id, part)
        if not boxes:
            return
        from ursina import Entity, application, color
        from ursina.shaders import lit_with_shadows_shader, unlit_shader
        from world.mesh_utils import batch_static_bucket

        root = self._parts[(site_id, part)] = Entity(parent=self._roots[site_id])
        lit_bucket = Entity(parent=root)
        static_unlit_bucket = Entity(parent=root)
        fx_list: list[
            tuple[Any, str, tuple[float, float, float], tuple[float, float, float], tuple[int, int, int]]
        ] = []

        for pos, scale, rgb, rot, emissive, fx_tag in boxes:
            if emissive and (fx_tag in ("flame_outer", "flame_core") or fx_tag.startswith(("smoke_", "plume_"))):
                is_smoke = fx_tag.startswith(("smoke_", "plume_"))
                if is_smoke:
                    w_idx = int(fx_tag.split("_", 1)[1])
                    init_t = (0.18 + (w_idx / 7.0) * 0.72) % 1.0
                    init_a = math.sin(math.pi * init_t)
                    ent_col = color.rgba32(rgb[0], rgb[1], rgb[2], int(150 * init_a * init_a))
                else:
                    ent_col = color.rgb32(*rgb)
                ent = Entity(
                    parent=root,
                    model="cube",
                    position=pos,
                    scale=scale,
                    rotation=rot,
                    color=ent_col,
                    shader=unlit_shader,
                    unlit=True,
                )
                fx_list.append((ent, fx_tag, pos, scale, rgb))
            elif emissive:
                Entity(
                    parent=static_unlit_bucket,
                    model="cube",
                    position=pos,
                    scale=scale,
                    rotation=rot,
                    color=color.rgb32(*rgb),
                    shader=unlit_shader,
                    unlit=True,
                )
            else:
                Entity(
                    parent=lit_bucket,
                    model="cube",
                    position=pos,
                    scale=scale,
                    rotation=rot,
                    color=color.rgb32(*rgb),
                    shader=lit_with_shadows_shader,
                )

        self._fx_nodes[site_id].extend(fx_list)
        if getattr(application, "base", None) is not None:
            batch_static_bucket(lit_bucket, emissive=False, name=f"outpost_lit_{part}_{site_id}")
            if getattr(static_unlit_bucket, "children", None):
                batch_static_bucket(static_unlit_bucket, emissive=True, name=f"outpost_unlit_{part}_{site_id}")

    def sync(self, snapshot: Mapping[str, tuple[Any, ...]]) -> None:
        """Rebuild only the forts whose `(stage, sponsor_guild, tier)` changed, and only the plots that did."""
        for sid, root in self._roots.items():
            raw = snapshot.get(sid, ("bivouac", "", 1))
            want_key = (str(raw[0]), str(raw[1]) if len(raw) >= 2 else "", int(raw[2]) if len(raw) >= 3 else 1,
                        tuple(raw[3]) if len(raw) >= 4 else ())
            have = self._active_keys.get(sid)
            if have != want_key:
                self._active_keys[sid] = want_key
                ground = self._ground_fn(sid)
                if have is None or have[:3] != want_key[:3]:
                    self._build_part(sid, "fort", outpost_stage_boxes(*want_key[:3], ground))
                if have is None or have[3] != want_key[3]:
                    from world.fort_works_visuals import works_boxes

                    self._build_part(sid, "plots", works_boxes(want_key[3], ground))
            want_enabled = self._in_range.get(sid, True)
            if root.enabled != want_enabled:
                root.enabled = want_enabled

    def set_cull(self, px: float, pz: float, prop_r2: float) -> None:
        """Distance-cull outpost hierarchies at 10 Hz alongside other overworld fixtures."""
        for sid, root in self._roots.items():
            site = self._sites[sid]
            near = ((site.x - px) ** 2 + (site.z - pz) ** 2) <= prop_r2
            self._in_range[sid] = near
            if near and sid in self._fields:
                from world.fort_fields import field_boxes

                items = self._fields.pop(sid)       # the wood on this tick, the ore field on the next
                half = [i for i in items if (i.x < 0.0) == (items[-1].x < 0.0)]
                rest = tuple(i for i in items if i not in half)
                if rest:
                    self._fields[sid] = rest
                self._build_part(sid, "wood" if half[0].x < 0.0 else "ore", field_boxes(site, tuple(half), self._ground_fn(sid)))
            if root.enabled != near:
                root.enabled = near

    def update(self, time_s: float) -> None:
        """Animate beacon and brazier flicker and smoldering sacked-outpost smoke plumes while visible."""
        from ursina import color

        for sid, root in self._roots.items():
            if not root.enabled:
                continue
            fx_list = self._fx_nodes.get(sid)
            if not fx_list:
                continue
            phase_off = (_crc(sid) % 17) * 0.37
            t = time_s + phase_off
            for ent, tag, base_pos, base_sc, rgb in fx_list:
                if tag == "flame_outer":
                    f = 0.92 + 0.14 * math.sin(t * 7.2)
                    ent.scale_y = base_sc[1] * f
                    ent.y = (base_pos[1] - base_sc[1] * 0.5) + ent.scale_y * 0.5
                elif tag == "flame_core":
                    f = 0.90 + 0.18 * math.sin(t * 9.6 + 0.9)
                    ent.scale_y = base_sc[1] * f
                    ent.y = (base_pos[1] - base_sc[1] * 0.5) + ent.scale_y * 0.5
                elif tag.startswith("plume_"):      # chimney smoke: drifts up and away from where it was placed
                    idx = int(tag.split("_", 1)[1])
                    u = (t * 0.11 + idx / 7.0) % 1.0
                    a = math.sin(math.pi * u)
                    ent.position = (base_pos[0] + 1.5 * u * u + 0.2 * math.sin(u * 7.0 + idx), base_pos[1] + 4.2 * u, base_pos[2])
                    ent.scale = tuple(s * (0.7 + 1.5 * u) for s in base_sc)
                    ent.color = color.rgba32(rgb[0], rgb[1], rgb[2], int(150 * a))
                elif tag.startswith("smoke_"):
                    idx = int(tag.split("_", 1)[1])
                    phase = idx / 7.0
                    speed = 0.17 + 0.03 * (idx % 3)
                    u = (t * speed + phase) % 1.0
                    a = math.sin(math.pi * u)
                    smoke_h = 2.45
                    base_y = 0.42
                    sway = math.sin(u * 6.8 + phase * 9.0)
                    ent.y = base_y + u * smoke_h
                    ent.x = base_pos[0] + sway * 0.24 * u
                    ent.z = base_pos[2] + math.cos(u * 5.2 + phase * 7.0) * 0.16 * u
                    ent.rotation_z = sway * 19.0
                    w_xz = base_sc[0] * (0.85 + 0.65 * u)
                    ent.scale = (w_xz, base_sc[1] * (0.70 + 1.15 * u), w_xz)
                    ent.color = color.rgba32(rgb[0], rgb[1], rgb[2], int(155 * a * a))
