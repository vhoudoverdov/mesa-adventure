"""Immaculate high-lord cathedral-estate architecture & decor for Valor.

Shared between `world.tomb_scene.TombScene` (3D geometry) and
`world.tomb_dungeon.TombRoomWorldData` (table/statue/fireplace colliders) so
visual props and movement collision stay in exact lockstep.
"""
from __future__ import annotations

from dataclasses import dataclass
import zlib
from typing import Any, Callable


BoxFn = Callable[..., Any]


@dataclass(frozen=True)
class ValorTableSpec:
    x: float
    z: float
    half_x: float
    half_z: float
    along_x: bool


@dataclass(frozen=True)
class ValorStatueSpec:
    x: float
    z: float
    facing_deg: float  # 0=+Z, 90=+X, 180=-Z, -90=-X


@dataclass(frozen=True)
class ValorWallMountSpec:
    wall_dir: str  # "N" | "S" | "E" | "W"
    along: float
    kind: str  # "fireplace" | "moose" | "dragon" | "lancet_window"


@dataclass(frozen=True)
class ValorRoomPlan:
    carpet_rgb: tuple[int, int, int]
    carpet_accent: tuple[int, int, int]
    has_dining_table: bool
    table: ValorTableSpec | None
    statues: tuple[ValorStatueSpec, ...]
    wall_mounts: tuple[ValorWallMountSpec, ...]
    sun_wall: str  # which wall casts the magical golden sunbeams into the room


def _roll(room_id: int, salt: str) -> int:
    return zlib.crc32(f"valor|{room_id}|{salt}".encode()) & 0xFFFFFFFF


def _clear_of_doors(x: float, z: float, hx: float, hz: float, doors: dict[str, int], clearance: float) -> bool:
    for d in doors:
        if d == "N" and abs(x) < clearance and (hz - z) < clearance + 0.6:
            return False
        if d == "S" and abs(x) < clearance and (z + hz) < clearance + 0.6:
            return False
        if d == "E" and abs(z) < clearance and (hx - x) < clearance + 0.6:
            return False
        if d == "W" and abs(z) < clearance and (x + hx) < clearance + 0.6:
            return False
    return True


def valor_room_plan(spec: Any) -> ValorRoomPlan:
    """Deterministically plan Valor's carpets, banquet tables, unlit fireplaces, trophies, sunbeams & statue rows."""
    rid = int(spec.room_id)
    hx = float(spec.half_x)
    hz = float(spec.half_z)
    doors: dict[str, int] = dict(spec.doors)
    pillars = [(float(p.x), float(p.z)) for p in spec.pillars]
    chest_pts = [(float(m.x), float(m.z)) for m in getattr(spec, "monsters", ()) if getattr(m, "species_id", "") == "loot_chest"]

    # Carpet palette: rich royal crimson-burgundy (majority) or imperial sapphire-navy with gold weave
    if _roll(rid, "carpet") % 3 == 0:
        carpet_rgb = (34, 58, 108)
        carpet_accent = (56, 86, 146)
    else:
        carpet_rgb = (138, 26, 44)
        carpet_accent = (168, 42, 60)

    # Decide if this room hosts a grand set banquet table (never in Room 0 foyer, sanctum, terraced or tiny rooms)
    is_foyer = (rid == 0)
    is_sanctum = (spec.archetype == "sun_sanctum")
    want_table = (not is_foyer) and (not is_sanctum) and (not spec.floor_zones) and (hx >= 8.2 and hz >= 8.2) and (_roll(rid, "table") % 10 < 5)
    table: ValorTableSpec | None = None
    if want_table:
        along_x = hx >= hz
        thx = min(2.45, hx * 0.24) if along_x else 0.84
        thz = 0.84 if along_x else min(2.45, hz * 0.24)
        # Ensure center table does not collide with any pillar or doorway approach
        ok = True
        for px, pz in pillars:
            if abs(px) < thx + 1.55 and abs(pz) < thz + 1.55:
                ok = False
                break
        if ok:
            for cx_m, cz_m in chest_pts:
                if abs(cx_m) < thx + 1.65 and abs(cz_m) < thz + 1.65:
                    ok = False
                    break
        if ok and _clear_of_doors(0.0, 0.0, hx, hz, doors, max(thx, thz) + 1.6):
            table = ValorTableSpec(0.0, 0.0, thx, thz, along_x)

    # Doorless walls can host an unlit ornamental fireplace (~55% of rooms) and mounted beast trophy heads
    doorless = [w for w in ("N", "E", "W", "S") if w not in doors]
    wall_mounts: list[ValorWallMountSpec] = []
    used_fireplace_wall: str | None = None

    # Prefer N or E/W wall for the unlit ornamental fireplace so the cutaway camera (usually looking from S/SW) shows it clearly
    fp_candidates = [w for w in ("N", "E", "W") if w in doorless]
    if fp_candidates and (rid == 0 or _roll(rid, "fireplace") % 100 < 58):
        fp_wall = fp_candidates[_roll(rid, "fp_pick") % len(fp_candidates)]
        wall_mounts.append(ValorWallMountSpec(fp_wall, 0.0, "fireplace"))
        used_fireplace_wall = fp_wall

    # Pick a high wall to cast the magical golden sunbeams into the room (prefer N or W so beams slant visibly)
    sun_wall = "N" if ("N" != used_fireplace_wall) else "W"
    sun_span = hx if sun_wall in ("N", "S") else hz
    if sun_wall not in doors:
        win_us = (-sun_span * 0.36, sun_span * 0.36) if sun_span >= 8.2 else (0.0,)
    else:
        win_us = (-sun_span * 0.52, sun_span * 0.52) if sun_span >= 8.2 else ()
    for wu in win_us:
        wall_mounts.append(ValorWallMountSpec(sun_wall, round(wu, 2), "lancet_window"))

    # Mounted beast trophy heads (moose & exotic dragons) on walls clear of fireplace & lancet windows
    trophy_walls = [w for w in ("N", "E", "W", "S") if w != used_fireplace_wall and w != sun_wall]
    for w_idx, w in enumerate(trophy_walls):
        span = hx if w in ("N", "S") else hz
        has_door = w in doors
        if not has_door:
            offsets = (-span * 0.42, span * 0.42) if span >= 8.5 else (0.0,)
        elif span >= 8.4:
            offsets = (-span * 0.54, span * 0.54)
        else:
            offsets = ()
        for o_idx, u in enumerate(offsets):
            # Mix Highland Moose (Pinecrest-style) and Exotic Dragon heads across the castle
            kind = "dragon" if (_roll(rid, f"trophy_{w}_{o_idx}") % 2 == 0) else "moose"
            wall_mounts.append(ValorWallMountSpec(w, round(u, 2), kind))

    # Solemn symmetrical rows of statues lining the aisles (ready to later animate selected ones!)
    statues: list[ValorStatueSpec] = []
    # Run statue rows along the longer axis (or N-S by default)
    ns_aisle = hz >= hx
    if ns_aisle:
        row_x = min(hx - 2.35, max(3.2, hx * 0.52))
        zs = (-hz * 0.46, 0.0, hz * 0.46) if hz >= 10.0 else (-hz * 0.36, hz * 0.36)
        cand_statues = [
            (-row_x, z, 90.0) for z in zs
        ] + [
            (row_x, z, -90.0) for z in zs
        ]
    else:
        row_z = min(hz - 2.35, max(3.2, hz * 0.52))
        xs = (-hx * 0.46, 0.0, hx * 0.46) if hx >= 10.0 else (-hx * 0.36, hx * 0.36)
        cand_statues = [
            (x, -row_z, 0.0) for x in xs
        ] + [
            (x, row_z, 180.0) for x in xs
        ]

    for sx, sz, fdeg in cand_statues:
        if abs(sx) > hx - 1.65 or abs(sz) > hz - 1.65:
            continue
        if not _clear_of_doors(sx, sz, hx, hz, doors, 2.75):
            continue
        if any((sx - px) ** 2 + (sz - pz) ** 2 < 2.25 ** 2 for px, pz in pillars):
            continue
        if any((sx - cx_m) ** 2 + (sz - cz_m) ** 2 < 1.85 ** 2 for cx_m, cz_m in chest_pts):
            continue
        if table is not None and abs(sx - table.x) < table.half_x + 1.55 and abs(sz - table.z) < table.half_z + 1.55:
            continue
        if spec.return_portal_pos is not None:
            rpx, rpz = spec.return_portal_pos
            if (sx - rpx) ** 2 + (sz - rpz) ** 2 < 2.6 ** 2:
                continue
        statues.append(ValorStatueSpec(round(sx, 2), round(sz, 2), fdeg))

    return ValorRoomPlan(
        carpet_rgb=carpet_rgb,
        carpet_accent=carpet_accent,
        has_dining_table=(table is not None),
        table=table,
        statues=tuple(statues),
        wall_mounts=tuple(wall_mounts),
        sun_wall=sun_wall,
    )


def _banquet_chair_positions(t: ValorTableSpec) -> list[tuple[float, float, float, float]]:
    """Return `(along, side, chx, chz)` for every dining chair around a Valor banquet table."""
    sx = t.half_x * 2.0
    sz = t.half_z * 2.0
    length = sx if t.along_x else sz
    n_seats = max(2, min(4, int(length // 1.15)))
    spacing = (length - 0.90) / max(1, n_seats - 1) if n_seats > 1 else 0.0
    ch_off = (t.half_z + 0.34) if t.along_x else (t.half_x + 0.34)
    out: list[tuple[float, float, float, float]] = []
    for si in range(n_seats):
        along = -0.5 * (length - 0.90) + si * spacing if n_seats > 1 else 0.0
        for side in (-1.0, 1.0):
            chx = t.x + (along if t.along_x else side * ch_off)
            chz = t.z + (side * ch_off if t.along_x else along)
            out.append((along, side, chx, chz))
    return out


def valor_room_colliders(spec: Any) -> list[tuple[float, float, float]]:
    """Return `(x, z, radius)` colliders for Valor's dining tables, chairs, statue plinths & fireplaces."""
    plan = valor_room_plan(spec)
    out: list[tuple[float, float, float]] = []
    if plan.table is not None:
        t = plan.table
        if t.along_x:
            step = max(0.85, t.half_x * 0.72)
            for ox in (-step, 0.0, step):
                out.append((t.x + ox, t.z, 0.92))
        else:
            step = max(0.85, t.half_z * 0.72)
            for oz in (-step, 0.0, step):
                out.append((t.x, t.z + oz, 0.92))
        # Solid colliders for every high-backed dining chair around the table
        for _along, side, chx, chz in _banquet_chair_positions(t):
            cx = chx + (0.0 if t.along_x else side * 0.04)
            cz = chz + (side * 0.04 if t.along_x else 0.0)
            out.append((cx, cz, 0.36))
    for st in plan.statues:
        out.append((st.x, st.z, 0.68))
    hx, hz = float(spec.half_x), float(spec.half_z)
    for wm in plan.wall_mounts:
        if wm.kind == "fireplace":
            if wm.wall_dir == "N":
                out.append((wm.along, hz - 0.65, 1.15))
            elif wm.wall_dir == "S":
                out.append((wm.along, -hz + 0.65, 1.15))
            elif wm.wall_dir == "E":
                out.append((hx - 0.65, wm.along, 1.15))
            else:
                out.append((-hx + 0.65, wm.along, 1.15))
    return out


def build_valor_room_details(
    spec: Any,
    box: BoxFn,
    ground_b: Any,
    lit_b: Any,
    unlit_b: Any,
) -> None:
    """Emit all immaculate Valor estate furnishings, cold hearths, trophies, sunbeams & statue rows."""
    plan = valor_room_plan(spec)
    hx, hz, cy = float(spec.half_x), float(spec.half_z), float(spec.ceil_y)

    # Palette
    ivory = (232, 220, 194)
    ivory_hi = (246, 236, 210)
    ivory_dark = (182, 168, 142)
    gold = (224, 180, 74)
    gold_hi = (248, 216, 114)
    gold_dark = (166, 126, 46)
    mahogany = (78, 38, 28)
    mahogany_hi = (108, 56, 38)
    silver = (212, 218, 228)
    crystal = (188, 224, 246)
    hearth_void = (24, 22, 26)
    iron = (44, 46, 54)
    cold_wood = (76, 54, 38)
    sun_pane = (255, 228, 146)
    sun_beam = (255, 224, 136)
    sun_pool = (252, 218, 124)

    # 1. Plush woven estate carpet & doorway runners (strictly stepped Y planes above 0.030 marble tiles;
    #    skip central carpet if room has a raised split_terrace floor zone)
    if not spec.floor_zones:
        cw = max(3.6, hx * 1.18)
        cd = max(3.6, hz * 1.18)
        box(ground_b, (0.0, 0.040, 0.0), (cw, 0.018, cd), plan.carpet_rgb)
        # Gold embroidered outer border frame (4 non-overlapping strips at y = 0.056)
        bw = 0.18
        box(ground_b, (0.0, 0.056, cd * 0.5 - bw * 0.5 - 0.12), (cw - 0.24, 0.014, bw), gold)
        box(ground_b, (0.0, 0.056, -cd * 0.5 + bw * 0.5 + 0.12), (cw - 0.24, 0.014, bw), gold)
        box(ground_b, (cw * 0.5 - bw * 0.5 - 0.12, 0.056, 0.0), (bw, 0.014, cd - 0.24 - bw * 2.0 - 0.02), gold)
        box(ground_b, (-cw * 0.5 + bw * 0.5 + 0.12, 0.056, 0.0), (bw, 0.014, cd - 0.24 - bw * 2.0 - 0.02), gold)
        # Woven inner accent field + central diamond medallion
        box(ground_b, (0.0, 0.054, 0.0), (cw - 1.10, 0.012, cd - 1.10), plan.carpet_accent)
        if not plan.has_dining_table:
            med_s = min(2.4, min(cw, cd) * 0.34)
            box(ground_b, (0.0, 0.068, 0.0), (med_s, 0.012, med_s), gold, rot=(0, 45, 0))
            box(ground_b, (0.0, 0.080, 0.0), (med_s * 0.68, 0.012, med_s * 0.68), plan.carpet_rgb, rot=(0, 45, 0))

        # Carpet runners connecting the central carpet cleanly to each active doorway
        for d in spec.doors:
            if d == "N" and hz - cd * 0.5 > 0.3:
                rlen = (hz - 0.45) - cd * 0.5
                rcz = cd * 0.5 + rlen * 0.5
                box(ground_b, (0.0, 0.040, rcz), (2.10, 0.018, rlen), plan.carpet_rgb)
                for sgn in (-1.0, 1.0):
                    box(ground_b, (sgn * 0.90, 0.056, rcz), (0.14, 0.014, rlen - 0.04), gold)
            elif d == "S" and hz - cd * 0.5 > 0.3:
                rlen = (hz - 0.45) - cd * 0.5
                rcz = -cd * 0.5 - rlen * 0.5
                box(ground_b, (0.0, 0.040, rcz), (2.10, 0.018, rlen), plan.carpet_rgb)
                for sgn in (-1.0, 1.0):
                    box(ground_b, (sgn * 0.90, 0.056, rcz), (0.14, 0.014, rlen - 0.04), gold)
            elif d == "E" and hx - cw * 0.5 > 0.3:
                rlen = (hx - 0.45) - cw * 0.5
                rcx = cw * 0.5 + rlen * 0.5
                box(ground_b, (rcx, 0.040, 0.0), (rlen, 0.018, 2.10), plan.carpet_rgb)
                for sgn in (-1.0, 1.0):
                    box(ground_b, (rcx, 0.056, sgn * 0.90), (rlen - 0.04, 0.014, 0.14), gold)
            elif d == "W" and hx - cw * 0.5 > 0.3:
                rlen = (hx - 0.45) - cw * 0.5
                rcx = -cw * 0.5 - rlen * 0.5
                box(ground_b, (rcx, 0.040, 0.0), (rlen, 0.018, 2.10), plan.carpet_rgb)
                for sgn in (-1.0, 1.0):
                    box(ground_b, (rcx, 0.056, sgn * 0.90), (rlen - 0.04, 0.014, 0.14), gold)

    # 2. Grand Banquet Table with Expensive Dining Ware, Goblets & High-Backed Chairs
    if plan.table is not None:
        _emit_banquet_table(box, lit_b, plan.table, mahogany, mahogany_hi, ivory_hi, gold, gold_hi, silver, crystal, plan.carpet_rgb)

    # 3. Wall Mounts: Unlit Ornamental Fireplaces, Moose & Dragon Trophy Heads, Tall Golden Lancet Windows + Sunbeams
    for wm in plan.wall_mounts:
        if wm.kind == "fireplace":
            _emit_unlit_fireplace(box, lit_b, wm.wall_dir, wm.along, hx, hz, cy, ivory, ivory_hi, ivory_dark, gold, gold_dark, hearth_void, iron, cold_wood)
        elif wm.kind == "moose":
            _emit_moose_trophy(box, lit_b, wm.wall_dir, wm.along, hx, hz, gold, mahogany)
        elif wm.kind == "dragon":
            _emit_dragon_trophy(box, lit_b, unlit_b, wm.wall_dir, wm.along, hx, hz, gold, gold_hi, mahogany)
        elif wm.kind == "lancet_window":
            _emit_golden_sunbeam_window(box, lit_b, unlit_b, ground_b, wm.wall_dir, wm.along, hx, hz, cy, ivory_hi, gold, sun_pane, sun_beam, sun_pool)

    # 4. Solemn Rows of Armored Ivory-and-Gold Sentinel Statues on Marble Plinths
    for st in plan.statues:
        _emit_sentinel_statue(box, lit_b, st, ivory, ivory_hi, ivory_dark, gold, gold_hi, gold_dark, silver)


def _emit_banquet_table(
    box: BoxFn,
    lit_b: Any,
    t: ValorTableSpec,
    mahogany: tuple[int, int, int],
    mahogany_hi: tuple[int, int, int],
    ivory_hi: tuple[int, int, int],
    gold: tuple[int, int, int],
    gold_hi: tuple[int, int, int],
    silver: tuple[int, int, int],
    crystal: tuple[int, int, int],
    velvet: tuple[int, int, int],
) -> None:
    """Build an immaculate mahogany banquet table laid with gold/silver tableware, chalices, decanters & chairs."""
    sx = t.half_x * 2.0
    sz = t.half_z * 2.0
    # Carved pedestal legs (seated cleanly below gold trim skirt at y=0.78)
    leg_span = (t.half_x - 0.55) if t.along_x else (t.half_z - 0.55)
    for sgn in (-1.0, 1.0):
        lx = t.x + (sgn * leg_span if t.along_x else 0.0)
        lz = t.z + (0.0 if t.along_x else sgn * leg_span)
        box(lit_b, (lx, 0.12, lz), (0.62 if not t.along_x else 0.34, 0.16, 0.62 if t.along_x else 0.34), mahogany)
        box(lit_b, (lx, 0.48, lz), (0.24, 0.56, 0.24), mahogany_hi)
        box(lit_b, (lx, 0.48, lz), (0.28, 0.10, 0.28), gold)
    # Polished tabletop + gilded trim skirt + ivory silk table runner
    box(lit_b, (t.x, 0.88, t.z), (sx, 0.10, sz), mahogany)
    box(lit_b, (t.x, 0.80, t.z), (sx - 0.12, 0.06, sz - 0.12), gold)
    if t.along_x:
        box(lit_b, (t.x, 0.942, t.z), (sx - 0.18, 0.024, 0.46), ivory_hi)
        box(lit_b, (t.x, 0.962, t.z), (sx - 0.26, 0.014, 0.08), gold_hi)
    else:
        box(lit_b, (t.x, 0.942, t.z), (0.46, 0.024, sz - 0.18), ivory_hi)
        box(lit_b, (t.x, 0.962, t.z), (0.08, 0.014, sz - 0.26), gold_hi)

    # Central unlit gilded candelabrum / tiered epergne & crystal wine decanters
    box(lit_b, (t.x, 1.04, t.z), (0.34, 0.14, 0.34), gold)
    box(lit_b, (t.x, 1.28, t.z), (0.12, 0.34, 0.12), gold_hi)
    box(lit_b, (t.x, 1.49, t.z), (0.52 if t.along_x else 0.09, 0.08, 0.09 if t.along_x else 0.52), gold)
    for cs in (-0.22, 0.0, 0.22):
        cx = t.x + (cs if t.along_x else 0.0)
        cz = t.z + (0.0 if t.along_x else cs)
        box(lit_b, (cx, 1.65, cz), (0.06, 0.24, 0.06), ivory_hi)  # unlit white wax taper

    # Place settings along both sides: silver charger plates, golden goblets, crystal wine glasses & chairs
    for idx, (along, side, chx, chz) in enumerate(_banquet_chair_positions(t)):
        si = idx // 2
        # Plate & goblet + crystal glass on the table
        px = t.x + (along if t.along_x else side * 0.48)
        pz = t.z + (side * 0.48 if t.along_x else along)
        box(lit_b, (px, 0.946, pz), (0.30, 0.028, 0.30), silver)
        box(lit_b, (px, 0.966, pz), (0.20, 0.018, 0.20), ivory_hi)
        gx = t.x + ((along + 0.22) if t.along_x else side * 0.34)
        gz = t.z + (side * 0.34 if t.along_x else (along + 0.22))
        box(lit_b, (gx, 1.02, gz), (0.09, 0.16, 0.09), gold_hi if si % 2 == 0 else crystal)
        box(lit_b, (gx, 1.12, gz), (0.12, 0.08, 0.12), gold if si % 2 == 0 else crystal)
        # High-backed velvet-and-gold dining chair tucked neatly beside the table
        box(lit_b, (chx, 0.26, chz), (0.42, 0.44, 0.42), mahogany)
        box(lit_b, (chx, 0.51, chz), (0.44, 0.08, 0.44), velvet)
        # Chair backrest resting cleanly on top of the seat (y = 0.55..1.41)
        bx = chx + (0.0 if t.along_x else side * 0.20)
        bz = chz + (side * 0.20 if t.along_x else 0.0)
        box(lit_b, (bx, 0.98, bz), (0.44 if t.along_x else 0.08, 0.86, 0.08 if t.along_x else 0.44), mahogany_hi)
        box(lit_b, (bx, 1.00, bz), (0.30 if t.along_x else 0.10, 0.62, 0.10 if t.along_x else 0.30), velvet)
        box(lit_b, (bx, 1.45, bz), (0.46 if t.along_x else 0.10, 0.08, 0.10 if t.along_x else 0.46), gold)


def _emit_unlit_fireplace(
    box: BoxFn,
    lit_b: Any,
    wall_dir: str,
    along: float,
    hx: float,
    hz: float,
    cy: float,
    ivory: tuple[int, int, int],
    ivory_hi: tuple[int, int, int],
    ivory_dark: tuple[int, int, int],
    gold: tuple[int, int, int],
    gold_dark: tuple[int, int, int],
    hearth_void: tuple[int, int, int],
    iron: tuple[int, int, int],
    cold_wood: tuple[int, int, int],
) -> None:
    """Build a grand carved marble & gilded fireplace — strictly UNLIT and ornamental."""
    is_ns = wall_dir in ("N", "S")
    in_s = -1.0 if wall_dir in ("N", "E") else 1.0
    wall_c = (hz - 0.14) if wall_dir == "N" else ((-hz + 0.14) if wall_dir == "S" else ((hx - 0.14) if wall_dir == "E" else (-hx + 0.14)))

    def _p(u: float, y: float, d: float) -> tuple[float, float, float]:
        c = wall_c + in_s * d
        return (along + u, y, c) if is_ns else (c, y, along + u)

    def _s(w: float, h: float, t: float) -> tuple[float, float, float]:
        return (w, h, t) if is_ns else (t, h, w)

    # Raised marble hearth slab
    box(lit_b, _p(0.0, 0.09, 0.52), _s(3.36, 0.18, 1.04), ivory_dark)
    box(lit_b, _p(0.0, 0.20, 0.52), _s(3.46, 0.06, 1.10), ivory_hi)
    # Surround jambs + dark cold firebox cavity
    box(lit_b, _p(0.0, 1.38, 0.34), _s(3.04, 2.30, 0.68), ivory)
    box(lit_b, _p(0.0, 1.02, 0.69), _s(1.66, 1.48, 0.06), hearth_void)
    # Cold iron grate & neatly stacked UNBURNED logs (zero fire/embers, cleanly proud of firebox void)
    box(lit_b, _p(0.0, 0.34, 0.84), _s(1.22, 0.08, 0.22), iron)
    for lx in (-0.42, 0.42):
        box(lit_b, _p(lx, 0.46, 0.98), _s(0.10, 0.30, 0.10), gold_dark)
    box(lit_b, _p(0.0, 0.46, 0.84), _s(0.96, 0.14, 0.16), cold_wood)
    box(lit_b, _p(0.0, 0.58, 0.84), _s(0.76, 0.12, 0.14), cold_wood)
    # Fluted pilasters flanking the firebox + gilded mantle shelf
    for sgn in (-1.0, 1.0):
        box(lit_b, _p(sgn * 1.18, 1.36, 0.72), _s(0.46, 2.24, 0.14), ivory_hi)
        box(lit_b, _p(sgn * 1.18, 2.32, 0.72), _s(0.52, 0.14, 0.18), gold)
    box(lit_b, _p(0.0, 2.58, 0.44), _s(3.48, 0.22, 0.92), ivory_hi)
    box(lit_b, _p(0.0, 2.72, 0.44), _s(3.56, 0.08, 0.96), gold)
    # Ornate mantlepiece urns + tall tapered marble chimney breast with gilded crest
    for sgn in (-1.0, 1.0):
        box(lit_b, _p(sgn * 1.24, 2.98, 0.62), _s(0.24, 0.42, 0.24), gold)
        box(lit_b, _p(sgn * 1.24, 3.24, 0.62), _s(0.16, 0.12, 0.16), ivory_hi)
    chim_h = max(2.2, cy - 2.95)
    box(lit_b, _p(0.0, 2.80 + chim_h * 0.5, 0.26), _s(2.34, chim_h, 0.52), ivory_dark)
    box(lit_b, _p(0.0, 3.95, 0.56), _s(1.38, 1.64, 0.08), gold)
    box(lit_b, _p(0.0, 3.95, 0.62), _s(1.10, 1.36, 0.05), ivory_hi)


def _emit_moose_trophy(
    box: BoxFn,
    lit_b: Any,
    wall_dir: str,
    along: float,
    hx: float,
    hz: float,
    gold: tuple[int, int, int],
    mahogany: tuple[int, int, int],
) -> None:
    """Mounted Highland Moose trophy head (Pinecrest-inspired) on a gilded walnut plaque."""
    is_ns = wall_dir in ("N", "S")
    in_s = -1.0 if wall_dir in ("N", "E") else 1.0
    wall_c = (hz - 0.14) if wall_dir == "N" else ((-hz + 0.14) if wall_dir == "S" else ((hx - 0.14) if wall_dir == "E" else (-hx + 0.14)))
    ty = 4.25
    fur_dk = (74, 52, 36)
    fur_md = (98, 70, 48)
    antler = (224, 212, 186)

    def _p(u: float, y: float, d: float) -> tuple[float, float, float]:
        c = wall_c + in_s * d
        return (along + u, y, c) if is_ns else (c, y, along + u)

    def _s(w: float, h: float, t: float) -> tuple[float, float, float]:
        return (w, h, t) if is_ns else (t, h, w)

    # Shield plaque + gold bevel
    box(lit_b, _p(0.0, ty, 0.08), _s(1.06, 1.24, 0.08), gold)
    box(lit_b, _p(0.0, ty, 0.14), _s(0.90, 1.08, 0.06), mahogany)
    # Sculpted moose neck, head, broad snout & dewlap bell
    box(lit_b, _p(0.0, ty - 0.06, 0.34), _s(0.42, 0.50, 0.36), fur_dk)
    box(lit_b, _p(0.0, ty + 0.04, 0.62), _s(0.36, 0.38, 0.36), fur_md)
    box(lit_b, _p(0.0, ty - 0.04, 0.90), _s(0.28, 0.24, 0.32), fur_dk)  # broad moose muzzle
    box(lit_b, _p(0.0, ty - 0.28, 0.52), _s(0.14, 0.24, 0.16), fur_dk)  # moose dewlap
    # Wide sweeping palmate antlers!
    for sgn in (-1.0, 1.0):
        box(lit_b, _p(sgn * 0.26, ty + 0.26, 0.56), _s(0.20, 0.14, 0.12), fur_md)  # ear
        box(lit_b, _p(sgn * 0.42, ty + 0.42, 0.58), _s(0.48, 0.12, 0.12), antler)  # brow beam
        box(lit_b, _p(sgn * 0.82, ty + 0.62, 0.64), _s(0.54, 0.36, 0.14), antler)  # broad palmate paddle
        for ti, (tu, ty_o) in enumerate(((0.66, 0.88), (0.86, 0.92), (1.06, 0.82))):
            box(lit_b, _p(sgn * tu, ty + ty_o, 0.66), _s(0.08, 0.22, 0.08), antler)


def _emit_dragon_trophy(
    box: BoxFn,
    lit_b: Any,
    unlit_b: Any,
    wall_dir: str,
    along: float,
    hx: float,
    hz: float,
    gold: tuple[int, int, int],
    gold_hi: tuple[int, int, int],
    mahogany: tuple[int, int, int],
) -> None:
    """Mounted Exotic Dragon Head trophy on a gilded heraldic plaque."""
    is_ns = wall_dir in ("N", "S")
    in_s = -1.0 if wall_dir in ("N", "E") else 1.0
    wall_c = (hz - 0.14) if wall_dir == "N" else ((-hz + 0.14) if wall_dir == "S" else ((hx - 0.14) if wall_dir == "E" else (-hx + 0.14)))
    ty = 4.35
    scale_dk = (52, 46, 58)
    scale_md = (84, 34, 42)
    horn = (232, 218, 184)
    tooth = (242, 238, 224)

    def _p(u: float, y: float, d: float) -> tuple[float, float, float]:
        c = wall_c + in_s * d
        return (along + u, y, c) if is_ns else (c, y, along + u)

    def _s(w: float, h: float, t: float) -> tuple[float, float, float]:
        return (w, h, t) if is_ns else (t, h, w)

    # Ornate gilded diamond-shield plaque
    box(lit_b, _p(0.0, ty, 0.08), _s(1.22, 1.40, 0.08), gold)
    box(lit_b, _p(0.0, ty, 0.14), _s(1.04, 1.22, 0.06), mahogany)
    # Sculpted dragon neck, armored skull, elongated snout & jaw with fangs
    box(lit_b, _p(0.0, ty - 0.04, 0.36), _s(0.50, 0.56, 0.42), scale_dk)
    box(lit_b, _p(0.0, ty + 0.10, 0.70), _s(0.56, 0.44, 0.46), scale_md)  # armored cranium
    box(lit_b, _p(0.0, ty + 0.06, 1.08), _s(0.36, 0.26, 0.48), scale_md)  # upper snout
    box(lit_b, _p(0.0, ty - 0.14, 0.96), _s(0.30, 0.14, 0.42), scale_dk)  # lower jaw
    # Dorsal gold crest ridge & fangs
    box(lit_b, _p(0.0, ty + 0.36, 0.76), _s(0.10, 0.18, 0.56), gold_hi)
    for sgn in (-1.0, 1.0):
        box(lit_b, _p(sgn * 0.13, ty - 0.05, 1.20), _s(0.06, 0.12, 0.06), tooth)
        # Gleaming amber-gem trophy eyes
        box(unlit_b, _p(sgn * 0.26, ty + 0.16, 0.84), _s(0.08, 0.08, 0.08), (255, 188, 58), emissive=True)
        # Sweeping backward-curved dragon horns & cheek frills
        box(lit_b, _p(sgn * 0.44, ty + 0.44, 0.48), _s(0.40, 0.16, 0.16), horn)
        box(lit_b, _p(sgn * 0.74, ty + 0.70, 0.34), _s(0.36, 0.14, 0.14), horn)
        box(lit_b, _p(sgn * 0.38, ty + 0.02, 0.56), _s(0.24, 0.14, 0.10), gold)


def _emit_golden_sunbeam_window(
    box: BoxFn,
    lit_b: Any,
    unlit_b: Any,
    ground_b: Any,
    wall_dir: str,
    along: float,
    hx: float,
    hz: float,
    cy: float,
    ivory_hi: tuple[int, int, int],
    gold: tuple[int, int, int],
    sun_pane: tuple[int, int, int],
    sun_beam: tuple[int, int, int],
    sun_pool: tuple[int, int, int],
) -> None:
    """Tall golden-lit Gothic lancet window casting a magical slanted golden sunbeam & floor light pool."""
    is_ns = wall_dir in ("N", "S")
    in_s = -1.0 if wall_dir in ("N", "E") else 1.0
    wall_c = (hz - 0.12) if wall_dir == "N" else ((-hz + 0.12) if wall_dir == "S" else ((hx - 0.12) if wall_dir == "E" else (-hx + 0.12)))
    wy = min(cy - 2.35, 5.85)
    wh = 3.20

    def _p(u: float, y: float, d: float) -> tuple[float, float, float]:
        c = wall_c + in_s * d
        return (along + u, y, c) if is_ns else (c, y, along + u)

    def _s(w: float, h: float, t: float) -> tuple[float, float, float]:
        return (w, h, t) if is_ns else (t, h, w)

    # Tall arched Gothic lancet frame + glowing golden-hour glass pane + gilded mullions
    box(lit_b, _p(0.0, wy, 0.06), _s(1.64, wh + 0.34, 0.10), ivory_hi)
    box(unlit_b, _p(0.0, wy, 0.13), _s(1.30, wh, 0.04), sun_pane, emissive=True)
    box(lit_b, _p(0.0, wy, 0.17), _s(0.09, wh, 0.04), gold)
    box(lit_b, _p(0.0, wy + 0.35, 0.17), _s(1.30, 0.08, 0.04), gold)
    box(lit_b, _p(0.0, wy - 0.55, 0.17), _s(1.30, 0.08, 0.04), gold)

    # Magical slanted golden sunbeam shafts pouring from the high window onto the estate floor!
    # 3 thin, stepped emissive light ribbons angling down at ~48 deg into the room
    beam_len = min(5.4, wy * 1.12)
    beam_d = beam_len * 0.48
    beam_y = max(1.6, wy * 0.52)
    rot_beam = (in_s * -44.0, 0.0, 0.0) if is_ns else (0.0, 0.0, in_s * 44.0)
    for bi, (bu, bw) in enumerate(((-0.34, 0.16), (0.0, 0.24), (0.34, 0.16))):
        box(
            unlit_b,
            _p(bu, beam_y + (bi % 2) * 0.12, beam_d),
            _s(bw, beam_len, 0.03),
            sun_beam if bi == 1 else sun_pane,
            rot=rot_beam,
            emissive=True,
        )
    # Warm golden sunbeam pool projected across the floor (y = 0.092, strictly above carpets & medallions)
    pool_d = min(max(2.6, beam_d * 1.65), (hz if is_ns else hx) * 0.72)
    box(ground_b, _p(0.0, 0.092, pool_d), _s(1.68, 0.010, 2.35), sun_pool, emissive=True)
    box(ground_b, _p(0.0, 0.104, pool_d), _s(1.06, 0.010, 1.56), sun_pane, emissive=True)


def _emit_sentinel_statue(
    box: BoxFn,
    lit_b: Any,
    st: ValorStatueSpec,
    ivory: tuple[int, int, int],
    ivory_hi: tuple[int, int, int],
    ivory_dark: tuple[int, int, int],
    gold: tuple[int, int, int],
    gold_hi: tuple[int, int, int],
    gold_dark: tuple[int, int, int],
    silver: tuple[int, int, int],
) -> None:
    """Emit a solemn, motionless armored ivory-and-gold Sentinel Statue standing on a marble plinth."""
    x, z = st.x, st.z
    # Determine local right (rx, rz) and forward (fx, fz) unit vectors from facing_deg
    if abs(st.facing_deg - 90.0) < 1.0:
        fx, fz, rx, rz = 1.0, 0.0, 0.0, -1.0
    elif abs(st.facing_deg + 90.0) < 1.0:
        fx, fz, rx, rz = -1.0, 0.0, 0.0, 1.0
    elif abs(st.facing_deg - 180.0) < 1.0:
        fx, fz, rx, rz = 0.0, -1.0, -1.0, 0.0
    else:
        fx, fz, rx, rz = 0.0, 1.0, 1.0, 0.0

    def _p(right: float, y: float, fwd: float) -> tuple[float, float, float]:
        return (x + rx * right + fx * fwd, y, z + rz * right + fz * fwd)

    def _s(w_right: float, h: float, d_fwd: float) -> tuple[float, float, float]:
        if abs(fx) > 0.5:
            return (d_fwd, h, w_right)
        return (w_right, h, d_fwd)

    # Stepped marble & gold plinth (seated cleanly above 0.056 carpet borders)
    box(lit_b, (x, 0.20, z), (1.16, 0.26, 1.16), ivory_dark)
    box(lit_b, (x, 0.45, z), (0.94, 0.24, 0.94), ivory)
    box(lit_b, (x, 0.61, z), (1.02, 0.08, 1.02), gold)
    # Armored greaves & boots (standing at attention)
    for sgn in (-1.0, 1.0):
        box(lit_b, _p(sgn * 0.16, 0.72, 0.04), _s(0.20, 0.16, 0.28), gold_dark)
        box(lit_b, _p(sgn * 0.16, 1.06, 0.0), _s(0.18, 0.52, 0.20), ivory_hi)
    # Fluted cuirass, waist tasset & gold belt
    box(lit_b, _p(0.0, 1.40, 0.0), _s(0.56, 0.20, 0.34), gold)
    box(lit_b, _p(0.0, 1.76, 0.0), _s(0.58, 0.54, 0.36), ivory_hi)
    box(lit_b, _p(0.0, 1.78, 0.19), _s(0.14, 0.44, 0.04), gold_hi)  # breastplate crest
    # Sculpted pauldrons & armored arms
    for sgn in (-1.0, 1.0):
        box(lit_b, _p(sgn * 0.38, 1.98, 0.0), _s(0.24, 0.22, 0.32), gold)
        box(lit_b, _p(sgn * 0.38, 1.60, 0.04), _s(0.16, 0.54, 0.18), ivory)
    # Great helm with vertical visor slit & gilded plume crest
    box(lit_b, _p(0.0, 2.24, 0.0), _s(0.34, 0.38, 0.34), ivory_hi)
    box(lit_b, _p(0.0, 2.24, 0.18), _s(0.24, 0.05, 0.03), (38, 34, 30))  # visor slit
    box(lit_b, _p(0.0, 2.52, -0.02), _s(0.10, 0.22, 0.40), gold_hi)  # helm crest
    # Tall ceremonial gilded halberd planted upright beside right hand (cleanly stepped widths)
    box(lit_b, _p(0.50, 1.64, 0.14), _s(0.08, 1.98, 0.08), gold_dark)
    box(lit_b, _p(0.50, 2.86, 0.14), _s(0.05, 0.46, 0.18), silver)
    box(lit_b, _p(0.50, 2.74, 0.30), _s(0.03, 0.34, 0.16), gold_hi)
