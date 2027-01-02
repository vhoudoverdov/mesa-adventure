"""Shared engine-agnostic 3D exterior builders for all 7 tombs/dungeons.

Both `world.overworld_scene.OverworldScene` (live Ursina overworld) and
`wiki/export.py` (Three.js Explorer's Guide) invoke these exact builders via a
lightweight `add_box(pos, scale, rgb, *, rot_x=0.0, rot_y=0.0, rot_z=0.0, emissive=False)`
callback so the wiki always renders the literal in-game tomb structures.
"""
from __future__ import annotations

import math
from typing import Any, Callable


BoxEmitter = Callable[..., Any]


def _tomb_ashlar_panel(
    add_box: BoxEmitter,
    axis: str,
    wall_plane: float,
    out_s: float,
    u0: float,
    u1: float,
    y0: float,
    y1: float,
    n_rows: int,
    n_cols: int,
    shades: tuple[tuple[int, int, int], tuple[int, int, int], tuple[int, int, int], tuple[int, int, int]],
    seed_tag: int,
    *,
    gap_u: float = 0.028,
    gap_y: float = 0.028,
    d_out_std: float = 0.022,
    d_out_boss: float = 0.036,
    in_l_ev: float = 0.0,
    in_l_od: float = 0.0,
    in_r_ev: float = 0.0,
    in_r_od: float = 0.0,
) -> None:
    """Emit running-bond half-tile staggered ashlar/stone courses over a recessed mortar core."""
    if n_rows <= 0 or n_cols <= 0 or (y1 - y0) <= gap_y:
        return
    row_pitch = (y1 - y0) / float(n_rows)
    blk_h = max(0.06, row_pitch - gap_y)
    for r in range(n_rows):
        yc = y0 + (r + 0.5) * row_pitch
        is_odd = (r % 2 == 1)
        ra0 = u0 + (in_l_od if is_odd else in_l_ev)
        ra1 = u1 - (in_r_od if is_odd else in_r_ev)
        span_u = ra1 - ra0
        if span_u <= 0.12:
            continue
        eff_cols = max(1, min(n_cols, int(max(1.0, round(span_u / 0.26)))))
        weights = ([0.5] + [1.0] * (eff_cols - 1) + [0.5]) if (is_odd and eff_cols > 1) else ([1.0] * eff_cols)
        pitch_u = span_u / float(eff_cols)
        u_cur = ra0
        prev_sh = -1
        for c_idx, w_col in enumerate(weights):
            seg_w = w_col * pitch_u
            blk_u = max(0.07, seg_w - gap_u)
            uc = u_cur + 0.5 * seg_w
            u_cur += seg_w
            sh_idx = (seed_tag * 13 + r * 7 + c_idx * 11) % 4
            if c_idx > 0 and sh_idx == prev_sh:
                sh_idx = (sh_idx + 1 + ((r + c_idx) % 2)) % 4
            prev_sh = sh_idx
            bossed = ((seed_tag * 5 + r * 3 + c_idx * 7) % 4 == 2)
            d_in = 0.020 if bossed else 0.012
            d_out = d_out_boss if bossed else d_out_std
            thick = d_in + d_out
            nc = wall_plane + out_s * (0.5 * (d_out - d_in))
            if axis == "z":
                add_box((uc, yc, nc), (blk_u, blk_h, thick), shades[sh_idx])
            else:
                add_box((nc, yc, uc), (thick, blk_h, blk_u), shades[sh_idx])


def _tomb_quoins(
    add_box: BoxEmitter,
    cx_q: float,
    cz_q: float,
    sx_s: float,
    sz_s: float,
    y0: float,
    y1: float,
    n_rows: int,
    q_shades: tuple[tuple[int, int, int], ...],
    seed_tag: int = 0,
    *,
    arm_long: float = 0.34,
    arm_short: float = 0.20,
    proud: float = 0.048,
    gap_y: float = 0.028,
) -> None:
    """Emit single-box alternating long/short 90-degree corner quoins with zero internal Z-fighting."""
    if n_rows <= 0 or (y1 - y0) <= gap_y:
        return
    row_pitch = (y1 - y0) / float(n_rows)
    qh = max(0.06, row_pitch - gap_y)
    for r in range(n_rows):
        yc = y0 + (r + 0.5) * row_pitch
        even = (r % 2 == 0)
        reach_x = arm_long if even else arm_short
        reach_z = arm_short if even else arm_long
        qx_len = reach_x + proud
        qz_len = reach_z + proud
        px = cx_q + sx_s * (proud - 0.5 * qx_len)
        pz = cz_q + sz_s * (proud - 0.5 * qz_len)
        sh_i = 2 if ((seed_tag * 7 + r * 5) % 9 == 4 and len(q_shades) > 2) else ((r + seed_tag) % 2)
        add_box((px, yc, pz), (qx_len, qh, qz_len), q_shades[sh_i % len(q_shades)])


def _tomb_paver_grid(
    add_box: BoxEmitter,
    x0: float,
    x1: float,
    z0: float,
    z1: float,
    y_top_base: float,
    n_rows_z: int,
    n_cols_x: int,
    shades: tuple[tuple[int, int, int], tuple[int, int, int], tuple[int, int, int], tuple[int, int, int]],
    seed_tag: int,
    *,
    gap: float = 0.032,
) -> None:
    """Emit running-bond staggered horizontal flagstone pavers proud of a recessed grout slab."""
    pz = (z1 - z0) / float(n_rows_z)
    px = (x1 - x0) / float(n_cols_x)
    for rz in range(n_rows_z):
        zc = z0 + (rz + 0.5) * pz
        is_odd = (rz % 2 == 1)
        wts = ([0.5] + [1.0] * (n_cols_x - 1) + [0.5]) if (is_odd and n_cols_x > 1) else ([1.0] * n_cols_x)
        x_cur = x0
        prev_sh = -1
        for cx_i, wt in enumerate(wts):
            seg_w = wt * px
            xc = x_cur + 0.5 * seg_w
            x_cur += seg_w
            sh_i = (seed_tag * 13 + rz * 7 + cx_i * 11) % 4
            if cx_i > 0 and sh_i == prev_sh:
                sh_i = (sh_i + 1 + ((rz + cx_i) % 2)) % 4
            prev_sh = sh_i
            proud = ((seed_tag * 3 + rz * 5 + cx_i * 7) % 4 == 2)
            yb = y_top_base - (0.014 if proud else 0.010)
            yt = y_top_base + (0.028 if proud else 0.018)
            add_box((xc, 0.5 * (yb + yt), zc), (max(0.10, seg_w - gap), yt - yb, max(0.10, pz - gap)), shades[sh_i])


def _tomb_textured_rock_slab(
    add_box: BoxEmitter,
    center: tuple[float, float, float],
    scale: tuple[float, float, float],
    core_rgb: tuple[int, int, int],
    shades: tuple[tuple[int, int, int], tuple[int, int, int], tuple[int, int, int], tuple[int, int, int]],
    seed_tag: int,
    *,
    rot_x: float = 0.0,
    rot_y: float = 0.0,
    rot_z: float = 0.0,
    faces: tuple[str, ...] = ("+y", "+z", "+x", "-x"),
    grid_x: int = 3,
    grid_y: int = 2,
    grid_z: int = 3,
    gap: float = 0.036,
    edge_inset: float = 0.055,
    d_out_std: float = 0.028,
    d_out_boss: float = 0.058,
) -> None:
    """Emit a recessed dark rock core wrapped with staggered stratified stone relief on exposed faces.

    Uses the exact Ursina/Panda3D Euler rotation matrix (`Ry(rot_y) @ Rx(rot_x) @ Rz(rot_z)`) so every
    relief slab stays strictly parallel to its host boulder face with zero coplanar Z-fighting.
    """
    cx, cy, cz = center
    sx, sy, sz = scale
    add_box((cx, cy, cz), (sx, sy, sz), core_rgb, rot_x=rot_x, rot_y=rot_y, rot_z=rot_z)

    rx, ry, rz = math.radians(rot_x), math.radians(rot_y), math.radians(rot_z)
    cxr, sxr = math.cos(rx), math.sin(rx)
    cyr, syr = math.cos(ry), math.sin(ry)
    czr, szr = math.cos(rz), math.sin(rz)
    # R = Ry @ Rx @ Rz
    r00 = cyr * czr + syr * sxr * szr
    r01 = -cyr * szr + syr * sxr * czr
    r02 = syr * cxr
    r10 = cxr * szr
    r11 = cxr * czr
    r12 = -sxr
    r20 = -syr * czr + cyr * sxr * szr
    r21 = syr * szr + cyr * sxr * czr
    r22 = cyr * cxr

    def _to_world(lx: float, ly: float, lz: float) -> tuple[float, float, float]:
        return (
            cx + r00 * lx + r01 * ly + r02 * lz,
            cy + r10 * lx + r11 * ly + r12 * lz,
            cz + r20 * lx + r21 * ly + r22 * lz,
        )

    hx, hy, hz = sx * 0.5, sy * 0.5, sz * 0.5
    d_in = 0.014

    # Map each face name -> (axis_idx, sign, u_span, v_span, n_rows, n_cols)
    face_defs = {
        "+y": (1, 1.0, sx - 2.0 * edge_inset, sz - 2.0 * edge_inset, grid_z, grid_x),
        "-y": (1, -1.0, sx - 2.0 * edge_inset, sz - 2.0 * edge_inset, grid_z, grid_x),
        "+z": (2, 1.0, sx - 2.0 * edge_inset, sy - 2.0 * edge_inset, grid_y, grid_x),
        "-z": (2, -1.0, sx - 2.0 * edge_inset, sy - 2.0 * edge_inset, grid_y, grid_x),
        "+x": (0, 1.0, sz - 2.0 * edge_inset, sy - 2.0 * edge_inset, grid_y, grid_z),
        "-x": (0, -1.0, sz - 2.0 * edge_inset, sy - 2.0 * edge_inset, grid_y, grid_z),
    }
    half_ext = (hx, hy, hz)

    for f_idx, fname in enumerate(faces):
        fdef = face_defs.get(fname)
        if fdef is None:
            continue
        ax, sgn, u_span, v_span, n_rows, n_cols = fdef
        if u_span <= gap * 2.0 or v_span <= gap * 2.0 or n_rows <= 0 or n_cols <= 0:
            continue
        row_h = v_span / float(n_rows)
        col_w = u_span / float(n_cols)
        v0 = -0.5 * v_span
        u0 = -0.5 * u_span
        for r in range(n_rows):
            vc = v0 + (r + 0.5) * row_h
            is_odd = (r % 2 == 1) and n_cols > 1
            wts = ([0.5] + [1.0] * (n_cols - 1) + [0.5]) if is_odd else ([1.0] * n_cols)
            u_cur = u0
            prev_sh = -1
            for c_i, wt in enumerate(wts):
                sw = wt * col_w
                uc = u_cur + 0.5 * sw
                u_cur += sw
                sh_i = (seed_tag * 17 + f_idx * 13 + r * 7 + c_i * 11) % 4
                if c_i > 0 and sh_i == prev_sh:
                    sh_i = (sh_i + 1 + ((r + c_i) % 2)) % 4
                prev_sh = sh_i
                bossed = ((seed_tag * 5 + f_idx * 3 + r * 7 + c_i * 9) % 4 == 1)
                d_out = d_out_boss if bossed else d_out_std
                thick = d_in + d_out
                nc = sgn * (half_ext[ax] + 0.5 * (d_out - d_in))
                bu = max(0.10, sw - gap)
                bv = max(0.10, row_h - gap)
                if ax == 1:  # ±Y face: u=X, v=Z
                    lx, ly, lz = uc, nc, vc
                    ts = (bu, thick, bv)
                elif ax == 2:  # ±Z face: u=X, v=Y
                    lx, ly, lz = uc, vc, nc
                    ts = (bu, bv, thick)
                else:  # ±X face: u=Z, v=Y
                    lx, ly, lz = nc, vc, uc
                    ts = (thick, bv, bu)
                add_box(_to_world(lx, ly, lz), ts, shades[sh_i], rot_x=rot_x, rot_y=rot_y, rot_z=rot_z)


def exterior_solid_footprints(emit: Callable[..., None], **kwargs: Any) -> list[tuple[float, float, float, float, float]]:
    """Walk-blocking footprints `(local_x, local_z, half_x, half_z, rot_y)` derived from an exterior builder.

    Replays `emit` with a capturing emitter and keeps every untilted box that occupies the player's
    body band (local y 0.6..1.2 overlap, >= 0.5 tall, >= 0.25 thick): carved masses, pillars, door
    jambs/posts, braziers and the glowing door-void panels that read as the threshold itself.
    Trim fully inside a larger kept box of the same heading is dropped. The overworld turns these
    into box colliders so the player stops just short of a doorway instead of standing inside it;
    entrance triggers fire well before that stop point.
    """
    boxes: list[tuple[float, float, float, float, float]] = []

    def _capture(pos, scale, rgb, *, rot_x=0.0, rot_y=0.0, rot_z=0.0, emissive=False):
        x, y, z = pos
        sx, sy, sz = scale
        if abs(rot_x) > 20.0 or abs(rot_z) > 20.0:
            return None
        if sy < 0.5 or y - sy * 0.5 > 1.2 or y + sy * 0.5 < 0.6 or min(sx, sz) < 0.25:
            return None
        boxes.append((float(x), float(z), float(sx) * 0.5, float(sz) * 0.5, float(rot_y)))
        return None

    emit(_capture, **kwargs)
    boxes.sort(key=lambda b: -(b[2] * b[3]))
    kept: list[tuple[float, float, float, float, float]] = []
    for bx, bz, hx, hz, rot in boxes:
        contained = any(
            krot == rot and abs(bx - kx) + hx <= khx + 0.12 and abs(bz - kz) + hz <= khz + 0.12
            for kx, kz, khx, khz, krot in kept
        )
        if not contained:
            kept.append((bx, bz, hx, hz, rot))
    return kept


def exterior_walkable_surfaces(
    emit: Callable[..., None], **kwargs: Any
) -> list[tuple[float, float, float, float, float, float]]:
    """Walkable step/apron/platform decks `(local_x, local_z, half_x, half_z, y_top, rot_y)` from an exterior builder.

    Replays `emit` and captures low horizontal slabs, stairs, daises, and boardwalk courses
    (`0.06 <= y_top <= 0.72`, `y_bot <= 0.45`, untilted). Individual pavers/planks sitting atop a
    backing slab bump that slab's `y_top` instead of emitting dozens of micro-decks, and adjacent
    co-planar planks (e.g. a timber landing boardwalk on narrow stringers) merge into one deck.
    Tiny prop bases (`max(sx, sz) < 1.2`) such as brazier/column plinths are excluded.
    """
    slabs: list[tuple[float, float, float, float, float, float]] = []
    small: list[tuple[float, float, float, float, float, float]] = []

    def _capture(pos, scale, rgb, *, rot_x=0.0, rot_y=0.0, rot_z=0.0, emissive=False):
        if emissive or abs(rot_x) > 15.0 or abs(rot_z) > 15.0:
            return None
        x, y, z = pos
        sx, sy, sz = scale
        y_top = float(y) + float(sy) * 0.5
        y_bot = float(y) - float(sy) * 0.5
        if y_top < 0.06 or y_top > 0.72 or y_bot > 0.45:
            return None
        if min(sx, sz) < 0.30 or max(sx, sz) < 0.40:
            return None
        entry = (float(x), float(z), float(sx) * 0.5, float(sz) * 0.5, y_top, float(rot_y))
        if max(sx, sz) >= 1.2:
            slabs.append(entry)
        else:
            small.append(entry)
        return None

    emit(_capture, **kwargs)
    slabs.sort(key=lambda b: -(b[2] * b[3]))

    # Collapse small pavers sitting on top of a wider backing slab into that slab's top height.
    loose: list[tuple[float, float, float, float, float, float]] = []
    for bx, bz, hx, hz, yt, rot in small:
        absorbed = False
        for i, (kx, kz, khx, khz, kyt, krot) in enumerate(slabs):
            if krot == rot and abs(bx - kx) + hx <= khx + 0.12 and abs(bz - kz) + hz <= khz + 0.12:
                if yt >= kyt - 0.04 and yt <= kyt + 0.06:
                    if yt > kyt:
                        slabs[i] = (kx, kz, khx, khz, yt, krot)
                    absorbed = True
                    break
        if not absorbed:
            loose.append((bx, bz, hx, hz, yt, rot))

    # Merge adjacent co-planar loose planks (e.g. multi-board boardwalk landings without a full backing slab).
    clusters: list[list[float]] = []  # [min_x, max_x, min_z, max_z, max_yt, rot]
    for bx, bz, hx, hz, yt, rot in loose:
        b_x0, b_x1, b_z0, b_z1 = bx - hx, bx + hx, bz - hz, bz + hz
        hit = None
        for cl in clusters:
            if cl[5] == rot and abs(cl[4] - yt) <= 0.03:
                if b_x0 <= cl[1] + 0.08 and b_x1 >= cl[0] - 0.08 and b_z0 <= cl[3] + 0.08 and b_z1 >= cl[2] - 0.08:
                    hit = cl
                    break
        if hit is not None:
            hit[0] = min(hit[0], b_x0)
            hit[1] = max(hit[1], b_x1)
            hit[2] = min(hit[2], b_z0)
            hit[3] = max(hit[3], b_z1)
            hit[4] = max(hit[4], yt)
        else:
            clusters.append([b_x0, b_x1, b_z0, b_z1, yt, rot])

    # Run one transitive merge pass in case plank rows joined out of order.
    merged_any = True
    while merged_any:
        merged_any = False
        for i in range(len(clusters)):
            for j in range(i + 1, len(clusters)):
                a, b = clusters[i], clusters[j]
                if a[5] == b[5] and abs(a[4] - b[4]) <= 0.03:
                    if a[0] <= b[1] + 0.08 and a[1] >= b[0] - 0.08 and a[2] <= b[3] + 0.08 and a[3] >= b[2] - 0.08:
                        a[0] = min(a[0], b[0])
                        a[1] = max(a[1], b[1])
                        a[2] = min(a[2], b[2])
                        a[3] = max(a[3], b[3])
                        a[4] = max(a[4], b[4])
                        clusters.pop(j)
                        merged_any = True
                        break
            if merged_any:
                break

    for x0, x1, z0, z1, yt, rot in clusters:
        hx, hz = (x1 - x0) * 0.5, (z1 - z0) * 0.5
        if max(hx, hz) >= 0.60:
            slabs.append(((x0 + x1) * 0.5, (z0 + z1) * 0.5, hx, hz, yt, rot))

    return slabs


def emit_sun_tomb_exterior(add_box: BoxEmitter, *, include_flames: bool = True) -> None:
    """Sunken Sun Tomb: Petra / Indiana Jones carved sandstone temple facade with staggered ashlar, quoins & strata."""
    rock_shale = (108, 46, 34)
    rock_red = (168, 78, 56)
    rock_ochre = (196, 98, 66)
    sand_mortar = (96, 62, 40)
    sand_dark = (146, 96, 62)
    sand_mid = (188, 128, 78)
    sand_light = (218, 162, 98)
    sand_pale = (234, 184, 118)
    gold_carved = (242, 192, 62)

    cliff_shades = (rock_red, rock_ochre, (152, 68, 48), (182, 88, 60))
    sand_shades = (sand_mid, (202, 142, 88), (172, 114, 68), (196, 136, 82))
    paver_shades = (sand_dark, sand_mid, (134, 86, 56), (164, 110, 70))
    quoin_shades = (sand_light, sand_mid, sand_dark)

    # 1. Stratified Red-Rock Mesa Cliff Backing & Craggy Wing Buttresses
    add_box((0.0, 3.60, 2.25), (11.10, 8.10, 5.20), rock_shale)
    for st_i, (sy0, sy1, hw_c) in enumerate((
        (0.10, 1.85, 5.45),
        (1.92, 3.65, 5.30),
        (3.72, 5.45, 5.10),
        (5.52, 7.25, 4.75),
    )):
        add_box((0.0, 0.5 * (sy0 + sy1), 2.25), (hw_c * 2.0, sy1 - sy0, 5.10), rock_shale)
        _tomb_ashlar_panel(
            add_box, "z", 4.80, 1.0, -hw_c + 0.18, hw_c - 0.18, sy0 + 0.03, sy1 - 0.03,
            n_rows=2, n_cols=7, shades=cliff_shades, seed_tag=10 + st_i,
            gap_u=0.044, gap_y=0.032, d_out_std=0.040, d_out_boss=0.085,
        )
        for sx_c in (-1.0, 1.0):
            _tomb_ashlar_panel(
                add_box, "x", sx_c * hw_c, sx_c, 0.10, 4.68, sy0 + 0.03, sy1 - 0.03,
                n_rows=2, n_cols=4, shades=cliff_shades, seed_tag=15 + st_i * 2 + (0 if sx_c < 0 else 1),
                gap_u=0.044, gap_y=0.032, d_out_std=0.040, d_out_boss=0.085,
            )
    # Craggy red-rock wing buttresses flanking the facade (coarse sedimentary strata in each wing's tilted frame)
    coarse_shades = (rock_red, (150, 66, 46), rock_ochre, (176, 84, 56))
    crown_shades = (rock_ochre, (212, 114, 72), rock_red, (186, 92, 60))
    for w_s, sgn in enumerate((-1.0, 1.0)):
        cx_w, cz_w = sgn * 5.35, 0.72
        ang_w = -sgn * 14.0
        rad_w = math.radians(ang_w)
        sin_w, cos_w = math.sin(rad_w), math.cos(rad_w)

        def _wing_box(pos, sc, rgb, rot_y=0.0, rot_x=0.0, rot_z=0.0, emissive=False):
            lx, ly, lz = pos
            wx = cx_w + lz * sin_w + lx * cos_w
            wz = cz_w + lz * cos_w - lx * sin_w
            add_box((wx, ly, wz), sc, rgb, rot_y=ang_w + rot_y, rot_x=rot_x, rot_z=rot_z, emissive=emissive)

        # Recessed shale core + coarse 3x2 horizontal strata slabs on front, outer & rear faces
        _wing_box((0.0, 2.35, 0.0), (3.10, 5.50, 4.10), rock_shale)
        _tomb_ashlar_panel(
            _wing_box, "z", -2.05, -1.0, -1.38, 1.38, 0.08, 4.98,
            n_rows=3, n_cols=2, shades=coarse_shades, seed_tag=80 + w_s * 10,
            gap_u=0.068, gap_y=0.062, d_out_std=0.065, d_out_boss=0.115,
        )
        _tomb_ashlar_panel(
            _wing_box, "x", sgn * 1.55, sgn, -1.86, 1.86, 0.08, 4.98,
            n_rows=3, n_cols=2, shades=coarse_shades, seed_tag=81 + w_s * 10,
            gap_u=0.068, gap_y=0.062, d_out_std=0.065, d_out_boss=0.115,
        )
        _tomb_ashlar_panel(
            _wing_box, "z", 2.05, 1.0, -1.38, 1.38, 0.08, 4.98,
            n_rows=3, n_cols=2, shades=coarse_shades, seed_tag=82 + w_s * 10,
            gap_u=0.068, gap_y=0.062, d_out_std=0.065, d_out_boss=0.115,
        )
        # Wing cap rock slab (recessed core + coarse rim strata + broad cap plates)
        cap_x = sgn * 0.20
        _wing_box((cap_x, 5.36, 0.08), (2.30, 0.52, 3.20), rock_shale)
        _tomb_ashlar_panel(
            _wing_box, "z", -1.52, -1.0, cap_x - 1.04, cap_x + 1.04, 5.14, 5.58,
            n_rows=1, n_cols=2, shades=crown_shades, seed_tag=83 + w_s * 10,
            gap_u=0.056, gap_y=0.036, d_out_std=0.048, d_out_boss=0.084,
        )
        _tomb_ashlar_panel(
            _wing_box, "x", cap_x + sgn * 1.15, sgn, -1.40, 1.56, 5.14, 5.58,
            n_rows=1, n_cols=2, shades=crown_shades, seed_tag=84 + w_s * 10,
            gap_u=0.056, gap_y=0.036, d_out_std=0.048, d_out_boss=0.084,
        )
        _tomb_ashlar_panel(
            _wing_box, "z", 1.68, 1.0, cap_x - 1.04, cap_x + 1.04, 5.14, 5.58,
            n_rows=1, n_cols=2, shades=crown_shades, seed_tag=85 + w_s * 10,
            gap_u=0.056, gap_y=0.036, d_out_std=0.048, d_out_boss=0.084,
        )
        _tomb_paver_grid(_wing_box, cap_x - 1.05, cap_x + 1.05, -1.42, 1.58, 5.62, 2, 2, crown_shades, seed_tag=86 + w_s * 10)

    # Upper mesa cap slabs crowning the tomb (coarse wide sedimentary bands & broad stepped cap plates)
    add_box((0.0, 7.62, 2.35), (8.40, 0.62, 4.20), rock_shale)
    for sz_m in (-1.0, 1.0):
        _tomb_ashlar_panel(
            add_box, "z", 2.35 + sz_m * 2.10, sz_m, -4.04, 4.04, 7.36, 7.88,
            n_rows=1, n_cols=4, shades=crown_shades, seed_tag=90 + (0 if sz_m < 0 else 1),
            gap_u=0.068, gap_y=0.040, d_out_std=0.052, d_out_boss=0.090,
        )
    for sx_m in (-1.0, 1.0):
        _tomb_ashlar_panel(
            add_box, "x", sx_m * 4.20, sx_m, 0.42, 4.28, 7.36, 7.88,
            n_rows=1, n_cols=2, shades=crown_shades, seed_tag=92 + (0 if sx_m < 0 else 1),
            gap_u=0.068, gap_y=0.040, d_out_std=0.052, d_out_boss=0.090,
        )
    _tomb_paver_grid(add_box, -4.02, 4.02, 0.42, 4.28, 7.93, 2, 4, crown_shades, seed_tag=94)

    add_box((0.0, 8.20, 2.45), (6.40, 0.44, 3.30), rock_shale)
    for sz_m in (-1.0, 1.0):
        _tomb_ashlar_panel(
            add_box, "z", 2.45 + sz_m * 1.65, sz_m, -3.04, 3.04, 8.02, 8.38,
            n_rows=1, n_cols=3, shades=crown_shades, seed_tag=95 + (0 if sz_m < 0 else 1),
            gap_u=0.064, gap_y=0.036, d_out_std=0.048, d_out_boss=0.082,
        )
    for sx_m in (-1.0, 1.0):
        _tomb_ashlar_panel(
            add_box, "x", sx_m * 3.20, sx_m, 0.96, 3.94, 8.02, 8.38,
            n_rows=1, n_cols=2, shades=crown_shades, seed_tag=97 + (0 if sx_m < 0 else 1),
            gap_u=0.064, gap_y=0.036, d_out_std=0.048, d_out_boss=0.082,
        )
    _tomb_paver_grid(add_box, -3.02, 3.02, 0.96, 3.94, 8.42, 2, 3, ((212, 114, 72), rock_ochre, rock_red, (198, 102, 66)), seed_tag=99)

    # 2. Staggered Sandstone Courtyard Apron & Stepped Threshold Stairs
    add_box((0.0, 0.06, -2.50), (6.64, 0.24, 2.64), sand_mortar)
    _tomb_paver_grid(add_box, -3.22, 3.22, -3.74, -1.96, 0.18, 3, 6, paver_shades, seed_tag=24)
    add_box((0.0, 0.24, -1.56), (5.24, 0.24, 1.44), sand_mortar)
    _tomb_paver_grid(add_box, -2.54, 2.54, -2.22, -1.24, 0.36, 2, 5, (sand_mid, sand_light, sand_dark, (198, 140, 86)), seed_tag=25)

    # 3. Monumental Carved Facade Flanking Walls (staggered sandstone ashlar + corner quoins) + 4 Multi-Drum Columns
    sq_l, sq_s, sq_g = 0.30, 0.18, 0.026
    for w_idx, wx_c in enumerate((-2.90, 2.90)):
        out_wx = -1.0 if wx_c < 0 else 1.0
        add_box((wx_c, 2.58, -0.58), (2.36, 4.44, 1.36), sand_mortar)
        _tomb_quoins(
            add_box, wx_c + out_wx * 1.18, -1.26, out_wx, -1.0, 0.42, 4.76, n_rows=8,
            q_shades=quoin_shades, seed_tag=30 + w_idx * 2, arm_long=sq_l, arm_short=sq_s, proud=0.044, gap_y=sq_g,
        )
        _tomb_quoins(
            add_box, wx_c - out_wx * 1.18, -1.26, -out_wx, -1.0, 0.42, 4.76, n_rows=8,
            q_shades=quoin_shades, seed_tag=31 + w_idx * 2, arm_long=sq_l, arm_short=sq_s, proud=0.044, gap_y=sq_g,
        )
        _tomb_ashlar_panel(
            add_box, "z", -1.26, -1.0, wx_c - 1.18, wx_c + 1.18, 0.42, 4.76,
            n_rows=8, n_cols=3, shades=sand_shades, seed_tag=34 + w_idx,
            gap_u=sq_g, gap_y=sq_g, d_out_std=0.022, d_out_boss=0.036,
            in_l_ev=sq_l + sq_g, in_l_od=sq_s + sq_g, in_r_ev=sq_l + sq_g, in_r_od=sq_s + sq_g,
        )
        _tomb_ashlar_panel(
            add_box, "x", wx_c + out_wx * 1.18, out_wx, -1.26, 0.02, 0.42, 4.76,
            n_rows=8, n_cols=2, shades=sand_shades, seed_tag=36 + w_idx,
            gap_u=sq_g, gap_y=sq_g, d_out_std=0.022, d_out_boss=0.036,
            in_l_ev=sq_s + sq_g, in_l_od=sq_l + sq_g,
        )
    # 4 Carved multi-drum fluted sandstone columns standing cleanly proud at z = -1.74
    drum_shades = (sand_light, sand_pale, (206, 150, 90), sand_light)
    for c_i, px in enumerate((-3.62, -1.72, 1.72, 3.62)):
        add_box((px, 0.50, -1.74), (0.86, 0.36, 0.86), sand_dark)
        add_box((px, 0.74, -1.74), (0.74, 0.12, 0.74), sand_mid)
        for d_i in range(5):
            dy_c = 1.18 + d_i * 0.76
            d_col = drum_shades[(c_i + d_i) % 4]
            add_box((px, dy_c, -1.74), (0.60, 0.70, 0.60), d_col)
            add_box((px, dy_c, -1.74), (0.56, 0.66, 0.56), sand_mid, rot_y=45.0)
            if d_i < 4:
                add_box((px, dy_c + 0.38, -1.74), (0.65, 0.05, 0.65), sand_dark)
        add_box((px, 4.68, -1.74), (0.76, 0.14, 0.76), sand_mid)
        add_box((px, 4.84, -1.74), (0.94, 0.18, 0.94), sand_dark)

    # 4. Tiered Ziggurat Entablature (staggered sandstone frieze blocks) & Carved Golden Sun-Disk Crest
    add_box((0.0, 5.02, -1.16), (8.76, 0.16, 1.92), sand_dark)
    for z_i, (zy0, zy1, zw_h, zz_c, z_depth, z_cols, z_base) in enumerate((
        (5.12, 5.66, 4.26, -1.12, 1.80, 9, sand_dark),
        (5.74, 6.32, 3.36, -0.98, 1.60, 7, sand_mid),
        (6.40, 6.94, 2.26, -0.86, 1.40, 5, sand_light),
    )):
        add_box((0.0, 0.5 * (zy0 + zy1), zz_c), (zw_h * 2.0, zy1 - zy0, z_depth), sand_mortar)
        _tomb_ashlar_panel(
            add_box, "z", zz_c - 0.5 * z_depth, -1.0, -zw_h + 0.10, zw_h - 0.10, zy0 + 0.03, zy1 - 0.03,
            n_rows=1, n_cols=z_cols,
            shades=(z_base, (min(242, z_base[0] + 16), min(210, z_base[1] + 14), min(160, z_base[2] + 10)), sand_dark, sand_light),
            seed_tag=40 + z_i, gap_u=0.026, gap_y=0.020, d_out_std=0.020, d_out_boss=0.032,
        )
        add_box((0.0, zy1 + 0.04, zz_c), (zw_h * 2.0 + 0.18, 0.08, z_depth + 0.14), sand_pale if z_i == 2 else sand_light)
    # Stepped Golden Sun-Disk emblem above the portal (strictly ordered Z planes)
    add_box((0.0, 5.95, -1.94), (1.42, 1.42, 0.14), gold_carved, rot_z=45.0, emissive=True)
    add_box((0.0, 5.95, -2.03), (1.12, 1.12, 0.08), (218, 152, 44))
    add_box((0.0, 5.95, -2.09), (0.68, 0.68, 0.08), sand_dark)
    add_box((0.0, 5.95, -2.15), (0.36, 0.36, 0.08), (255, 234, 128), emissive=True)

    # 5. Carved Portal Surround, Shadowed Temple Threshold & Twin Tiered Masonry Entrance Braziers
    for sgn_j in (-1.0, 1.0):
        add_box((sgn_j * 1.38, 2.38, -1.24), (0.36, 3.96, 0.34), sand_pale)
    add_box((0.0, 4.50, -1.26), (3.24, 0.32, 0.42), sand_pale)
    add_box((0.0, 2.20, -0.78), (2.46, 4.00, 0.50), (18, 12, 14), emissive=True)
    add_box((0.0, 1.85, -0.50), (1.70, 2.80, 0.16), (92, 46, 22), emissive=True)

    for bx in (-2.35, 2.35):
        add_box((bx, 0.30, -2.35), (0.98, 0.24, 0.98), sand_dark)
        add_box((bx, 0.74, -2.35), (0.76, 0.64, 0.76), sand_mid)
        add_box((bx, 0.74, -2.35), (0.82, 0.16, 0.82), sand_light)
        add_box((bx, 1.16, -2.35), (0.92, 0.18, 0.92), sand_dark)
        add_box((bx, 1.34, -2.35), (1.08, 0.18, 1.08), (64, 50, 42))
        if include_flames:
            add_box((bx, 1.72, -2.35), (0.42, 0.56, 0.42), (255, 138, 36), emissive=True)
            add_box((bx, 1.78, -2.35), (0.24, 0.36, 0.24), (255, 232, 124), emissive=True)


def emit_echoing_caverns_exterior(add_box: BoxEmitter) -> None:
    """Echoing Caverns: Ironpeak Minehead with stratified granite cliff, dwarven ashlar cheeks & iron-bolted timber frame."""
    gran_mortar = (48, 52, 60)
    gran_dark = (74, 78, 88)
    gran_mid = (98, 104, 116)
    gran_light = (128, 134, 148)
    oak_dark = (78, 50, 30)
    oak_mid = (112, 74, 44)
    oak_light = (138, 94, 58)
    iron = (46, 50, 58)
    brass = (216, 176, 74)

    cliff_shades = (gran_mid, gran_light, gran_dark, (112, 118, 130))
    ashlar_shades = (gran_light, (144, 150, 164), gran_mid, (116, 122, 136))

    # 1. Stratified Granite Mountain Cliff Mound
    add_box((0.0, 2.40, -1.95), (7.16, 5.10, 4.10), gran_mortar)
    for st_i, (sy0, sy1, hw_g) in enumerate(((0.08, 1.72, 3.52), (1.78, 3.40, 3.36), (3.46, 4.90, 3.10))):
        add_box((0.0, 0.5 * (sy0 + sy1), -1.95), (hw_g * 2.0, sy1 - sy0, 4.00), gran_mortar)
        _tomb_ashlar_panel(
            add_box, "z", -3.95, -1.0, -hw_g + 0.16, hw_g - 0.16, sy0 + 0.03, sy1 - 0.03,
            n_rows=2, n_cols=5, shades=cliff_shades, seed_tag=50 + st_i,
            gap_u=0.038, gap_y=0.030, d_out_std=0.034, d_out_boss=0.072,
        )
        for sx_g in (-1.0, 1.0):
            _tomb_ashlar_panel(
                add_box, "x", sx_g * hw_g, sx_g, -3.85, -0.10, sy0 + 0.03, sy1 - 0.03,
                n_rows=2, n_cols=3, shades=cliff_shades, seed_tag=54 + st_i * 2 + (0 if sx_g < 0 else 1),
                gap_u=0.038, gap_y=0.030, d_out_std=0.034, d_out_boss=0.072,
            )
    # Upper stratified granite crown slabs (recessed mortar core + staggered cliff strata + stepped outcrop capstones)
    add_box((0.0, 5.18, -2.05), (5.40, 0.78, 3.30), gran_mortar)
    for sz_c in (-1.0, 1.0):
        _tomb_ashlar_panel(
            add_box, "z", -2.05 + sz_c * 1.65, sz_c, -2.56, 2.56, 4.84, 5.52,
            n_rows=2, n_cols=4, shades=cliff_shades, seed_tag=70 + (0 if sz_c < 0 else 1),
            gap_u=0.036, gap_y=0.028, d_out_std=0.032, d_out_boss=0.064,
        )
    for sx_c in (-1.0, 1.0):
        _tomb_ashlar_panel(
            add_box, "x", sx_c * 2.70, sx_c, -3.56, -0.54, 4.84, 5.52,
            n_rows=2, n_cols=3, shades=cliff_shades, seed_tag=72 + (0 if sx_c < 0 else 1),
            gap_u=0.036, gap_y=0.028, d_out_std=0.032, d_out_boss=0.064,
        )
    _tomb_paver_grid(add_box, -2.50, 2.50, -3.52, -0.58, 5.57, 3, 5, cliff_shades, seed_tag=74)

    add_box((-0.45, 5.82, -2.15), (3.20, 0.46, 2.20), gran_mortar)
    for sz_c in (-1.0, 1.0):
        _tomb_ashlar_panel(
            add_box, "z", -2.15 + sz_c * 1.10, sz_c, -1.94, 1.04, 5.63, 6.01,
            n_rows=1, n_cols=3, shades=cliff_shades, seed_tag=75 + (0 if sz_c < 0 else 1),
            gap_u=0.034, gap_y=0.024, d_out_std=0.028, d_out_boss=0.056,
        )
    for sx_c in (-1.0, 1.0):
        _tomb_ashlar_panel(
            add_box, "x", -0.45 + sx_c * 1.60, sx_c, -3.14, -1.16, 5.63, 6.01,
            n_rows=1, n_cols=2, shades=cliff_shades, seed_tag=77 + (0 if sx_c < 0 else 1),
            gap_u=0.034, gap_y=0.024, d_out_std=0.028, d_out_boss=0.056,
        )
    _tomb_paver_grid(add_box, -1.92, 1.02, -3.12, -1.18, 6.05, 2, 3, cliff_shades, seed_tag=79)
    # Craggy peak outcrops breaking up the silhouette
    add_box((-0.95, 6.22, -2.35), (1.18, 0.30, 0.96), gran_light, rot_y=18.0)
    add_box((0.28, 6.18, -1.88), (0.86, 0.22, 0.78), gran_dark, rot_y=-24.0)

    # 2. Dressed Dwarven Granite Ashlar Retaining Wings & Corner Quoins flanking the Mine Portal
    gq_l, gq_s, gq_g = 0.28, 0.18, 0.026
    for w_i, sx_w in enumerate((-1.0, 1.0)):
        wx_c = sx_w * 2.75
        add_box((wx_c, 1.78, -0.35), (2.04, 3.56, 2.20), gran_mortar)
        _tomb_quoins(
            add_box, wx_c + sx_w * 1.02, 0.75, sx_w, 1.0, 0.06, 3.48, n_rows=6,
            q_shades=(gran_light, gran_mid, (150, 156, 170)), seed_tag=60 + w_i * 2,
            arm_long=gq_l, arm_short=gq_s, proud=0.042, gap_y=gq_g,
        )
        _tomb_quoins(
            add_box, wx_c - sx_w * 1.02, 0.75, -sx_w, 1.0, 0.06, 3.48, n_rows=6,
            q_shades=(gran_light, gran_mid, (150, 156, 170)), seed_tag=61 + w_i * 2,
            arm_long=gq_l, arm_short=gq_s, proud=0.042, gap_y=gq_g,
        )
        _tomb_ashlar_panel(
            add_box, "z", 0.75, 1.0, wx_c - 1.02, wx_c + 1.02, 0.06, 3.48,
            n_rows=6, n_cols=2, shades=ashlar_shades, seed_tag=64 + w_i,
            gap_u=gq_g, gap_y=gq_g, d_out_std=0.022, d_out_boss=0.034,
            in_l_ev=gq_l + gq_g, in_l_od=gq_s + gq_g, in_r_ev=gq_l + gq_g, in_r_od=gq_s + gq_g,
        )
        _tomb_ashlar_panel(
            add_box, "x", wx_c + sx_w * 1.02, sx_w, -1.35, 0.75, 0.06, 3.48,
            n_rows=6, n_cols=3, shades=ashlar_shades, seed_tag=66 + w_i,
            gap_u=gq_g, gap_y=gq_g, d_out_std=0.022, d_out_boss=0.034,
            in_r_ev=gq_s + gq_g, in_r_od=gq_l + gq_g,
        )
        add_box((wx_c, 3.62, -0.35), (2.22, 0.14, 2.38), gran_light)
    # Dressed stone portal over-arch brow & staggered ironstone threshold pavers + rail ties
    add_box((0.0, 3.66, 0.05), (3.44, 0.88, 1.40), gran_mortar)
    _tomb_ashlar_panel(
        add_box, "z", 0.75, 1.0, -1.66, 1.66, 3.26, 4.06,
        n_rows=2, n_cols=4, shades=ashlar_shades, seed_tag=68,
        gap_u=gq_g, gap_y=gq_g, d_out_std=0.022, d_out_boss=0.034,
    )
    add_box((0.0, 4.16, 0.10), (3.68, 0.14, 1.56), gran_light)
    add_box((0.0, 0.04, 1.15), (4.60, 0.12, 1.80), gran_mortar)
    _tomb_paver_grid(add_box, -2.20, 2.20, 0.34, 1.98, 0.10, 3, 5, cliff_shades, seed_tag=69)
    for tz_t in (0.62, 1.16, 1.70):
        add_box((0.0, 0.14, tz_t), (1.36, 0.05, 0.18), oak_dark)
    for rx_r in (-0.42, 0.42):
        add_box((rx_r, 0.185, 1.16), (0.08, 0.05, 1.56), (144, 152, 166))

    # 3. Heavy Iron-Strapped Oak Mine-Shaft Timber Archway, Lagging Planks & Brass Mining Lanterns
    for sx_p in (-1.0, 1.0):
        px_m = sx_p * 1.46
        add_box((px_m, 0.24, 0.72), (0.54, 0.22, 0.54), iron)
        add_box((px_m, 1.60, 0.72), (0.42, 2.68, 0.42), oak_mid)
        add_box((px_m + sx_p * 0.225, 1.60, 0.72), (0.04, 2.62, 0.28), oak_dark)
        for ib_y in (0.95, 1.95):
            add_box((px_m, ib_y, 0.72), (0.46, 0.09, 0.46), iron)
        # Diagonal knee-brace & bolted iron corner gusset plate
        add_box((sx_p * 1.08, 2.56, 0.70), (0.22, 0.88, 0.28), oak_dark, rot_z=sx_p * 42.0)
        add_box((px_m, 2.98, 1.005), (0.46, 0.44, 0.05), iron)
        add_box((px_m, 2.98, 1.048), (0.10, 0.10, 0.04), brass)
    # Cap-beam lintel, timber roof-lagging boards & gilded dwarven keystone crest
    add_box((0.0, 3.04, 0.72), (3.88, 0.42, 0.52), oak_light)
    add_box((0.0, 3.28, 0.72), (4.04, 0.08, 0.58), oak_dark)
    for lg_x in (-1.02, -0.51, 0.0, 0.51, 1.02):
        add_box((lg_x, 2.81, 0.46), (0.45, 0.07, 0.44), oak_mid if int(round(lg_x * 2)) % 2 == 0 else oak_dark)
    add_box((0.0, 3.06, 1.01), (0.58, 0.48, 0.06), iron)
    add_box((0.0, 3.06, 1.055), (0.34, 0.28, 0.04), brass, rot_z=45.0)
    # Recessed dark mine tunnel interior + faint subterranean crystal glimmer
    add_box((0.0, 1.48, 0.24), (2.56, 2.52, 0.34), (14, 14, 20), emissive=True)
    # Twin iron-caged glowing brass mining lanterns hanging on wrought-iron brackets
    for side in (-1.46, 1.46):
        add_box((side, 2.66, 1.08), (0.08, 0.08, 0.34), iron)
        add_box((side, 2.52, 1.20), (0.34, 0.08, 0.34), brass)
        add_box((side, 2.28, 1.20), (0.26, 0.36, 0.26), (255, 214, 96), emissive=True)
        add_box((side, 2.06, 1.20), (0.32, 0.07, 0.32), iron)

    # 4. Dwarven Runeforge Hold Crest on Portal Over-Arch, Wing Coal-Braziers & Spur Ore-Cart
    #    (strictly stepped Z planes >= 0.02u clear of over-arch ashlar at z = 0.75 + 0.034 = 0.784)
    rune_cyan = (76, 228, 248)
    ember_orange = (255, 148, 42)
    add_box((0.0, 3.70, 0.82), (1.42, 0.56, 0.05), iron)
    add_box((0.0, 3.58, 0.87), (0.64, 0.18, 0.05), brass)  # Dwarven horned anvil relief base
    add_box((0.0, 3.76, 0.87), (0.86, 0.14, 0.05), brass)  # Anvil horn & face
    add_box((0.0, 3.92, 0.91), (0.24, 0.10, 0.04), rune_cyan, emissive=True)
    for rx_w in (-0.52, 0.52):
        add_box((rx_w, 3.70, 0.87), (0.14, 0.28, 0.04), rune_cyan, emissive=True)

    # Flanking Dwarven stone-and-bronze coal braziers crowning the two granite ashlar wings (y_top = 3.69)
    for sx_b in (-1.0, 1.0):
        bx_w = sx_b * 2.75
        add_box((bx_w, 3.81, 0.10), (0.68, 0.24, 0.68), gran_dark)
        add_box((bx_w, 4.02, 0.10), (0.88, 0.18, 0.88), brass)
        add_box((bx_w, 4.18, 0.10), (0.60, 0.14, 0.60), ember_orange, emissive=True)

    # Loaded iron ore-cart parked on a spur beside the right retaining wing (clear of central portal!)
    cx_cart, cz_cart = 2.85, 1.56
    add_box((cx_cart, 0.16, cz_cart), (0.86, 0.10, 0.62), iron)
    add_box((cx_cart, 0.42, cz_cart), (0.94, 0.42, 0.68), gran_dark)
    add_box((cx_cart, 0.66, cz_cart), (1.02, 0.07, 0.76), brass)
    add_box((cx_cart - 0.16, 0.76, cz_cart), (0.28, 0.16, 0.28), rune_cyan, rot_y=28.0, emissive=True)
    add_box((cx_cart + 0.18, 0.75, cz_cart + 0.06), (0.24, 0.14, 0.24), (246, 192, 64), rot_y=-18.0, emissive=True)


def emit_ossuary_exterior(add_box: BoxEmitter) -> None:
    """The Ossuary: petrified-ashlar crypt pylons with interlocking quoins, stratified badlands mound,
    fossilized rib-arches, sculpted beast-skull pediment & amber resin veins."""
    stone_mortar = (64, 52, 42)
    stone_dark = (104, 88, 72)
    stone_mid = (142, 122, 98)
    stone_pale = (176, 158, 132)
    stone_hi = (198, 180, 152)
    bone_ivory = (224, 214, 190)
    bone_shade = (188, 176, 152)
    bone_bright = (242, 234, 214)
    amber_deep = (196, 114, 28)
    amber_glow = (255, 186, 56)
    amber_core = (255, 232, 126)

    mound_shades = (stone_dark, (118, 100, 82), (90, 76, 62), stone_mid)
    pylon_shades = (stone_mid, (158, 138, 112), (126, 108, 86), stone_pale)
    paver_shades = (stone_mid, stone_pale, (130, 112, 90), (164, 146, 120))

    # 1. Stratified Rear Petrified Badlands Crypt Mound & Staggered Bone-Sandstone Dais
    add_box((0.0, 2.95, -2.80), (11.50, 6.10, 4.30), stone_mortar)
    for st_i, (my0, my1, m_hw) in enumerate(((0.10, 2.05, 5.65), (2.12, 4.05, 5.45), (4.12, 5.85, 5.10))):
        add_box((0.0, 0.5 * (my0 + my1), -2.80), (m_hw * 2.0, my1 - my0, 4.20), stone_mortar)
        _tomb_ashlar_panel(
            add_box, "z", -4.90, -1.0, -m_hw + 0.18, m_hw - 0.18, my0 + 0.03, my1 - 0.03,
            n_rows=2, n_cols=7, shades=mound_shades, seed_tag=70 + st_i,
            gap_u=0.042, gap_y=0.030, d_out_std=0.036, d_out_boss=0.075,
        )
        for sx_m in (-1.0, 1.0):
            _tomb_ashlar_panel(
                add_box, "x", sx_m * m_hw, sx_m, -4.80, -0.80, my0 + 0.03, my1 - 0.03,
                n_rows=2, n_cols=3, shades=mound_shades, seed_tag=74 + st_i * 2 + (0 if sx_m < 0 else 1),
                gap_u=0.042, gap_y=0.030, d_out_std=0.036, d_out_boss=0.075,
            )
    add_box((0.0, 6.18, -2.45), (8.80, 0.72, 3.40), stone_mid)
    add_box((0.0, 6.72, -2.55), (6.40, 0.42, 2.60), stone_pale)
    # Stepped Bone-Sandstone Dais with running-bond flagstone pavers
    add_box((0.0, 0.10, 2.60), (7.64, 0.24, 3.64), stone_mortar)
    _tomb_paver_grid(add_box, -3.72, 3.72, 2.68, 4.34, 0.22, 3, 7, paver_shades, seed_tag=80)
    add_box((0.0, 0.28, 1.56), (5.84, 0.22, 2.24), stone_mortar)
    _tomb_paver_grid(add_box, -2.84, 2.84, 0.54, 2.60, 0.39, 3, 5, (stone_pale, stone_hi, stone_mid, (186, 168, 140)), seed_tag=81)

    # 2. Flanking Petrified-Stone Crypt Pylons (staggered ashlar + quoins + proud amber fossil veins & rib reliefs)
    oq_l, oq_s, oq_g = 0.30, 0.18, 0.026
    for p_i, sx in enumerate((-3.20, 3.20)):
        out_sx = -1.0 if sx < 0 else 1.0
        add_box((sx, 2.75, 0.70), (2.16, 4.66, 2.16), stone_mortar)
        for qx_s in (-1.0, 1.0):
            for qz_s in (-1.0, 1.0):
                _tomb_quoins(
                    add_box, sx + qx_s * 1.08, 0.70 + qz_s * 1.08, qx_s, qz_s, 0.44, 5.06, n_rows=8,
                    q_shades=(stone_hi, stone_pale, stone_mid), seed_tag=84 + p_i * 4 + (0 if qx_s < 0 else 2) + (0 if qz_s < 0 else 1),
                    arm_long=oq_l, arm_short=oq_s, proud=0.044, gap_y=oq_g,
                )
        _tomb_ashlar_panel(
            add_box, "z", 1.78, 1.0, sx - 1.08, sx + 1.08, 0.44, 5.06,
            n_rows=8, n_cols=3, shades=pylon_shades, seed_tag=92 + p_i,
            gap_u=oq_g, gap_y=oq_g, d_out_std=0.022, d_out_boss=0.036,
            in_l_ev=oq_l + oq_g, in_l_od=oq_s + oq_g, in_r_ev=oq_l + oq_g, in_r_od=oq_s + oq_g,
        )
        _tomb_ashlar_panel(
            add_box, "x", sx + out_sx * 1.08, out_sx, -0.38, 1.78, 0.44, 5.06,
            n_rows=8, n_cols=3, shades=pylon_shades, seed_tag=94 + p_i,
            gap_u=oq_g, gap_y=oq_g, d_out_std=0.022, d_out_boss=0.036,
            in_l_ev=oq_s + oq_g, in_l_od=oq_l + oq_g, in_r_ev=oq_s + oq_g, in_r_od=oq_l + oq_g,
        )
        add_box((sx, 5.20, 0.70), (2.40, 0.22, 2.44), stone_pale)
        add_box((sx, 5.42, 0.70), (2.56, 0.22, 2.56), stone_hi)
        # Carved fossil rib reliefs & glowing vertical amber vein stepped cleanly proud of pylon front ashlar (z_front = 1.816)
        for ry in (1.30, 2.30, 3.30, 4.30):
            add_box((sx, ry, 1.860), (1.36, 0.18, 0.06), bone_shade)
        add_box((sx, 2.65, 1.915), (0.32, 3.24, 0.05), amber_deep)
        add_box((sx, 2.65, 1.960), (0.16, 2.68, 0.04), amber_glow, emissive=True)

    # 3. Dressed Ashlar Gateway Lintel & Shadowed Crypt Threshold
    add_box((0.0, 5.16, 0.78), (4.30, 1.12, 2.16), stone_mortar)
    _tomb_ashlar_panel(
        add_box, "z", 1.86, 1.0, -2.06, 2.06, 4.66, 5.66,
        n_rows=2, n_cols=5, shades=(stone_pale, stone_hi, stone_mid, (186, 168, 140)), seed_tag=98,
        gap_u=oq_g, gap_y=oq_g, d_out_std=0.022, d_out_boss=0.036,
    )
    add_box((0.0, 5.80, 0.80), (4.56, 0.16, 2.34), stone_hi)
    for sgn_j in (-1.0, 1.0):
        add_box((sgn_j * 1.92, 2.50, 1.44), (0.34, 4.18, 0.56), stone_pale)
    add_box((0.0, 2.46, 0.95), (3.44, 4.24, 0.65), (18, 14, 16), emissive=True)
    add_box((0.0, 2.12, 0.70), (2.30, 3.20, 0.18), (94, 52, 20), emissive=True)

    # 4. Colossal Sculpted Beast-Skull Pediment (non-coplanar cranium, brow ridges, nasal bridge & fangs)
    add_box((0.0, 6.66, 1.42), (2.56, 1.62, 1.32), bone_ivory)
    add_box((0.0, 7.22, 1.44), (2.16, 0.34, 1.18), bone_shade)
    add_box((0.0, 6.38, 1.98), (0.34, 0.82, 0.22), bone_shade)  # Nasal ridge
    add_box((0.0, 5.80, 1.68), (1.66, 0.76, 0.96), bone_bright)  # Upper jaw (recessed cleanly below cranium)
    for tx in (-0.54, -0.18, 0.18, 0.54):
        add_box((tx, 5.24, 1.98), (0.18, 0.36, 0.18), bone_ivory)
    for ex in (-0.64, 0.64):
        sgn = -1.0 if ex < 0 else 1.0
        add_box((ex, 6.84, 2.04), (0.64, 0.14, 0.18), bone_bright, rot_z=sgn * -10.0)
        add_box((ex, 6.52, 2.11), (0.56, 0.44, 0.06), (26, 18, 16))
        add_box((ex, 6.52, 2.165), (0.32, 0.22, 0.04), amber_glow, emissive=True)
        # Sweeping segmented fossil horns curving outward and up from skull temples
        add_box((sgn * 1.62, 7.18, 1.42), (0.96, 0.44, 0.44), bone_shade, rot_z=sgn * 26.0)
        add_box((sgn * 2.42, 7.88, 1.42), (0.86, 0.35, 0.35), bone_ivory, rot_z=sgn * 54.0)
        add_box((sgn * 2.84, 8.68, 1.42), (0.50, 0.25, 0.25), bone_bright, rot_z=sgn * 74.0)

    # 5. Three Pairs of Colossal Curving Fossilized Rib-Arches with Dorsal Vertebra Keystones
    for rz, r_span, r_h in ((3.1, 4.5, 6.8), (1.7, 4.9, 7.6), (0.2, 5.1, 8.2)):
        for sgn in (-1.0, 1.0):
            add_box((sgn * r_span, 0.24, rz), (0.86, 0.46, 0.84), stone_dark)
            add_box((sgn * r_span, 1.54, rz), (0.58, 2.82, 0.56), bone_shade, rot_z=sgn * 12.0)
            add_box((sgn * (r_span - 0.34), 2.82, rz), (0.62, 0.18, 0.62), bone_ivory, rot_z=sgn * -6.0)
            add_box((sgn * (r_span - 0.86), 3.98, rz), (0.52, 2.56, 0.50), bone_ivory, rot_z=sgn * -24.0)
            add_box((sgn * (r_span - 2.35), r_h - 1.04, rz), (0.44, 2.28, 0.44), bone_bright, rot_z=sgn * -56.0)
        add_box((0.0, r_h + 0.16, rz), (0.90, 0.68, 0.78), bone_ivory)
        add_box((0.0, r_h + 0.72, rz), (0.28, 0.56, 0.46), bone_shade)

    # 6. Twin Masonry-Tiered Bone-Cairn Braziers flanking the entrance steps
    for bx in (-2.5, 2.5):
        add_box((bx, 0.36, 3.65), (1.12, 0.28, 1.12), stone_dark)
        add_box((bx, 0.78, 3.65), (0.88, 0.56, 0.88), stone_mid)
        add_box((bx, 1.20, 3.65), (1.18, 0.26, 1.18), bone_shade)
        add_box((bx, 1.58, 3.65), (0.54, 0.52, 0.54), amber_glow, emissive=True)
        add_box((bx, 1.80, 3.65), (0.28, 0.34, 0.28), amber_core, emissive=True)
        sgn = -1.0 if bx < 0 else 1.0
        add_box((bx + sgn * 1.35, 0.36, 4.15), (0.72, 0.72, 0.72), bone_ivory, rot_y=sgn * 22.0)
        add_box((bx + sgn * 1.95, 0.48, 3.75), (0.34, 0.96, 0.34), amber_glow, rot_z=sgn * -16.0, emissive=True)


def emit_shattered_keep_exterior(add_box: BoxEmitter) -> None:
    """Shattered Keep: ruined castle-in-shambles gatehouse dressed in staggered charred ashlar, interlocking quoins,
    broken spires, jagged portcullis & tattered Orc war-banners."""
    stone_mortar = (38, 36, 38)
    stone_dark = (68, 66, 64)
    stone_mid = (98, 94, 88)
    stone_light = (128, 122, 114)
    stone_pale = (150, 144, 134)
    iron_rust = (52, 54, 60)
    banner_red = (176, 36, 38)
    banner_dark = (120, 22, 26)

    wall_shades = (stone_mid, (112, 108, 100), (82, 78, 74), (104, 98, 92))
    dark_shades = (stone_dark, (82, 78, 76), (56, 54, 54), (74, 70, 68))
    quoin_shades = (stone_pale, stone_light, stone_mid)

    # 1. Staggered Charred-Basalt Flagstone Approach Steps & Quoined Rear Curtain Wall
    add_box((0.0, 0.12, 2.95), (7.64, 0.28, 3.04), stone_mortar)
    _tomb_paver_grid(add_box, -3.72, 3.72, 1.54, 4.38, 0.26, 4, 7, dark_shades, seed_tag=101)

    add_box((0.0, 3.25, -3.20), (12.80, 6.50, 3.10), stone_mortar)
    _tomb_ashlar_panel(
        add_box, "z", -1.65, 1.0, -3.40, 3.40, 0.15, 6.38,
        n_rows=10, n_cols=8, shades=dark_shades, seed_tag=102,
        gap_u=0.032, gap_y=0.028, d_out_std=0.024, d_out_boss=0.038,
    )
    _tomb_ashlar_panel(
        add_box, "z", -4.75, -1.0, -6.20, 6.20, 0.15, 6.38,
        n_rows=10, n_cols=12, shades=dark_shades, seed_tag=103,
        gap_u=0.032, gap_y=0.028, d_out_std=0.024, d_out_boss=0.038,
    )
    add_box((0.0, 6.58, -3.20), (13.04, 0.16, 3.32), stone_mid)
    for mx in (-5.0, -2.4, 2.2, 4.8):
        add_box((mx, 7.06, -1.96), (1.18, 0.80, 0.78), stone_mid)
        add_box((mx, 7.50, -1.96), (1.28, 0.08, 0.88), stone_light)

    # 2. Gatehouse Flanking Bastions (staggered ashlar + interlocking quoins) + Arched Lintel & Rusted Portcullis
    kq_l, kq_s, kq_g = 0.30, 0.18, 0.028
    for g_i, gx_c in enumerate((-2.80, 2.80)):
        out_gx = -1.0 if gx_c < 0 else 1.0
        add_box((gx_c, 3.02, 1.20), (2.36, 5.76, 2.16), stone_mortar)
        for qx_s in (-1.0, 1.0):
            _tomb_quoins(
                add_box, gx_c + qx_s * 1.18, 2.28, qx_s, 1.0, 0.30, 5.82, n_rows=9,
                q_shades=quoin_shades, seed_tag=106 + g_i * 2 + (0 if qx_s < 0 else 1),
                arm_long=kq_l, arm_short=kq_s, proud=0.046, gap_y=kq_g,
            )
        _tomb_ashlar_panel(
            add_box, "z", 2.28, 1.0, gx_c - 1.18, gx_c + 1.18, 0.30, 5.82,
            n_rows=9, n_cols=2, shades=wall_shades, seed_tag=110 + g_i,
            gap_u=kq_g, gap_y=kq_g, d_out_std=0.024, d_out_boss=0.038,
            in_l_ev=kq_l + kq_g, in_l_od=kq_s + kq_g, in_r_ev=kq_l + kq_g, in_r_od=kq_s + kq_g,
        )
        _tomb_ashlar_panel(
            add_box, "x", gx_c + out_gx * 1.18, out_gx, 0.20, 2.28, 0.30, 5.82,
            n_rows=9, n_cols=2, shades=wall_shades, seed_tag=112 + g_i,
            gap_u=kq_g, gap_y=kq_g, d_out_std=0.024, d_out_boss=0.038,
            in_r_ev=kq_s + kq_g, in_r_od=kq_l + kq_g,
        )
        add_box((gx_c, 5.96, 1.20), (2.54, 0.18, 2.30), stone_light)

    # Central Gatehouse Lintel & Broken Parapet Merlons
    add_box((0.0, 5.42, 1.22), (3.24, 1.24, 2.24), stone_mortar)
    _tomb_ashlar_panel(
        add_box, "z", 2.34, 1.0, -1.56, 1.56, 4.86, 5.98,
        n_rows=2, n_cols=4, shades=(stone_light, stone_pale, stone_mid, (138, 132, 122)), seed_tag=114,
        gap_u=kq_g, gap_y=kq_g, d_out_std=0.022, d_out_boss=0.036,
    )
    add_box((0.0, 6.12, 1.24), (3.44, 0.16, 2.46), stone_pale)
    add_box((0.0, 4.86, 2.38), (0.58, 0.44, 0.14), stone_pale)  # Keystone
    add_box((-1.10, 6.56, 1.72), (1.06, 0.72, 0.88), stone_mid)
    add_box((-1.10, 6.96, 1.72), (1.16, 0.08, 0.96), stone_light)
    add_box((1.38, 6.46, 1.72), (0.98, 0.66, 0.88), stone_mid, rot_z=-8.0)

    # Shadowed castle gateway + faint warm interior torch glow + jagged rusted iron portcullis
    add_box((0.0, 2.42, 1.35), (3.20, 4.60, 0.60), (16, 14, 18), emissive=True)
    add_box((0.0, 2.02, 1.06), (2.20, 3.40, 0.18), (88, 42, 22), emissive=True)
    for pbx, pbh in ((-1.10, 1.52), (-0.40, 1.24), (0.35, 1.62), (1.05, 1.14)):
        add_box((pbx, 4.76 - pbh * 0.5, 1.92), (0.12, pbh, 0.12), iron_rust)
    add_box((0.0, 4.30, 1.98), (3.10, 0.11, 0.10), iron_rust)
    add_box((0.0, 3.84, 1.98), (3.10, 0.09, 0.10), iron_rust)

    # Tattered crimson Orc war-banners stepped cleanly proud of gatehouse ashlar (z_ashlar_boss = 2.318)
    for bx_s in (-2.80, 2.80):
        add_box((bx_s, 4.88, 2.42), (1.12, 0.12, 0.12), iron_rust)
        add_box((bx_s, 3.68, 2.48), (0.86, 2.22, 0.05), banner_red)
        add_box((bx_s, 3.84, 2.525), (0.32, 0.44, 0.03), (222, 206, 174))
        add_box((bx_s - 0.18, 2.36, 2.49), (0.34, 0.54, 0.05), banner_dark, rot_z=8.0)
        add_box((bx_s + 0.22, 2.42, 2.50), (0.26, 0.42, 0.05), banner_dark, rot_z=-11.0)

    # 3. WEST TOWER: Tall Ashlar-Textured Castle Turret with Interlocking Quoins & Jagged Leaning Spire
    wx_t, wz_t, wh_t = -5.96, 0.40, 1.88
    add_box((wx_t, 4.82, wz_t), (wh_t * 2.0, 9.56, wh_t * 2.0), stone_mortar)
    for qx_s in (-1.0, 1.0):
        for qz_s in (-1.0, 1.0):
            _tomb_quoins(
                add_box, wx_t + qx_s * wh_t, wz_t + qz_s * wh_t, qx_s, qz_s, 0.16, 9.52, n_rows=14,
                q_shades=quoin_shades, seed_tag=120 + (0 if qx_s < 0 else 2) + (0 if qz_s < 0 else 1),
                arm_long=0.34, arm_short=0.20, proud=0.048, gap_y=0.030,
            )
    for f_i, (ax_w, sgn_w) in enumerate((("z", 1.0), ("z", -1.0), ("x", -1.0), ("x", 1.0))):
        if ax_w == "x" and sgn_w > 0:
            y_low_w = 6.05
            y_hi_w = 9.48
            n_rw = 5
            in_ev = 0.37
            in_od = 0.37
        else:
            y_low_w = 0.16
            y_hi_w = 9.52
            n_rw = 14
            in_ev = (0.34 if ax_w == "z" else 0.20) + 0.030
            in_od = (0.20 if ax_w == "z" else 0.34) + 0.030
        wp_w = (wz_t if ax_w == "z" else wx_t) + sgn_w * wh_t
        uc_w = wx_t if ax_w == "z" else wz_t
        _tomb_ashlar_panel(
            add_box, ax_w, wp_w, sgn_w, uc_w - wh_t, uc_w + wh_t, y_low_w, y_hi_w,
            n_rows=n_rw, n_cols=3, shades=wall_shades, seed_tag=126 + f_i,
            gap_u=0.030, gap_y=0.030, d_out_std=0.024, d_out_boss=0.038,
            in_l_ev=in_ev, in_l_od=in_od, in_r_ev=in_ev, in_r_od=in_od,
        )
    # West tower arrow slit + corbelled machicolation crown & stepped leaning broken slate spire
    add_box((wx_t, 6.45, wz_t + wh_t + 0.055), (0.36, 1.08, 0.05), stone_light)
    add_box((wx_t, 6.45, wz_t + wh_t + 0.092), (0.14, 0.86, 0.03), (18, 16, 22))
    add_box((wx_t, 9.74, wz_t), (4.06, 0.28, 4.06), stone_dark)
    add_box((wx_t, 10.04, wz_t), (4.30, 0.32, 4.30), stone_light)
    add_box((-6.96, 10.64, 1.40), (1.16, 0.88, 1.16), stone_mid)
    add_box((-6.96, 11.12, 1.40), (1.26, 0.08, 1.26), stone_pale)
    add_box((-4.96, 10.52, -0.60), (1.08, 0.66, 1.08), stone_mid)
    for sp_y, sp_w, sp_h, sp_x, sp_rz, sp_col in (
        (10.86, 2.74, 1.12, -6.00, 4.0, (58, 62, 74)),
        (11.92, 2.18, 1.10, -6.10, 7.0, (48, 52, 64)),
        (12.92, 1.56, 1.02, -6.24, 11.0, (58, 62, 74)),
        (13.82, 0.94, 0.92, -6.42, 16.0, (42, 46, 56)),
    ):
        add_box((sp_x, sp_y, 0.28), (sp_w, sp_h, sp_w), sp_col, rot_z=sp_rz)

    # 4. EAST TOWER: Half-Collapsed Ashlar Turret Sheared Off Diagonally + Tumbled Carved Rubble Pile
    ex_t, ez_t, eh_t = 5.96, 0.40, 1.88
    add_box((ex_t, 3.42, ez_t), (eh_t * 2.0, 6.76, eh_t * 2.0), stone_mortar)
    for qx_s in (-1.0, 1.0):
        for qz_s in (-1.0, 1.0):
            _tomb_quoins(
                add_box, ex_t + qx_s * eh_t, ez_t + qz_s * eh_t, qx_s, qz_s, 0.16, 6.68, n_rows=10,
                q_shades=quoin_shades, seed_tag=132 + (0 if qx_s < 0 else 2) + (0 if qz_s < 0 else 1),
                arm_long=0.34, arm_short=0.20, proud=0.048, gap_y=0.030,
            )
    for f_i, (ax_e, sgn_e) in enumerate((("z", 1.0), ("z", -1.0), ("x", 1.0))):
        wp_e = (ez_t if ax_e == "z" else ex_t) + sgn_e * eh_t
        uc_e = ex_t if ax_e == "z" else ez_t
        in_ev = (0.34 if ax_e == "z" else 0.20) + 0.030
        in_od = (0.20 if ax_e == "z" else 0.34) + 0.030
        _tomb_ashlar_panel(
            add_box, ax_e, wp_e, sgn_e, uc_e - eh_t, uc_e + eh_t, 0.16, 6.68,
            n_rows=10, n_cols=3, shades=wall_shades, seed_tag=138 + f_i,
            gap_u=0.030, gap_y=0.030, d_out_std=0.024, d_out_boss=0.038,
            in_l_ev=in_ev, in_l_od=in_od, in_r_ev=in_ev, in_r_od=in_od,
        )
    add_box((5.18, 7.22, -0.20), (2.18, 1.62, 2.36), stone_dark, rot_z=-12.0)
    add_box((6.78, 6.96, 1.22), (1.28, 1.06, 1.28), stone_light, rot_z=-18.0)
    add_box((8.40, 0.95, 2.60), (2.10, 1.80, 2.10), (56, 60, 70), rot_y=28.0, rot_z=-52.0)
    add_box((7.20, 0.55, 3.80), (1.40, 1.10, 1.30), stone_dark, rot_y=42.0, rot_z=16.0)
    add_box((6.40, 0.42, 4.90), (1.00, 0.80, 1.10), stone_light, rot_y=-18.0)
    add_box((8.05, 0.34, 4.45), (0.86, 0.62, 0.92), stone_mid, rot_y=15.0)

    # 5. Twin Tiered Iron War-Braziers
    for bx_f in (-2.40, 2.40):
        add_box((bx_f, 0.40, 3.40), (0.94, 0.28, 0.94), stone_dark)
        add_box((bx_f, 0.88, 3.40), (0.74, 0.68, 0.74), stone_mid)
        add_box((bx_f, 1.32, 3.40), (0.88, 0.18, 0.88), stone_light)
        add_box((bx_f, 1.50, 3.40), (1.02, 0.20, 1.02), iron_rust)
        add_box((bx_f, 1.88, 3.40), (0.44, 0.56, 0.44), (255, 132, 38), emissive=True)
        add_box((bx_f, 1.98, 3.40), (0.24, 0.34, 0.24), (255, 232, 120), emissive=True)


def emit_smugglers_grotto_exterior(add_box: BoxEmitter) -> None:
    """Smuggler's Grotto: stratified coastal sea-cliff cavern framed by clinker shipwreck ribs, bolted timber shoring,
    twin ship's lanterns, barnacle-and-kelp ledges, skull crest, and staggered driftwood smuggler boardwalk."""
    hill_mortar = (58, 62, 66)
    hill_sand = (178, 160, 132)
    hill_buff = (198, 182, 152)
    hill_rock = (118, 114, 108)
    cliff_wet = (62, 74, 78)
    drift_dark = (84, 58, 38)
    drift_mid = (122, 86, 54)
    drift_light = (154, 114, 76)
    iron = (52, 56, 64)
    brass = (212, 174, 72)
    kelp = (42, 114, 74)
    barnacle = (206, 200, 180)
    coral = (232, 104, 102)
    bone = (232, 224, 204)
    crimson = (176, 42, 44)

    cliff_shades = (hill_rock, (136, 130, 120), (98, 96, 94), hill_sand)
    sand_shades = (hill_sand, hill_buff, (158, 142, 116), (186, 170, 140))
    rock_core = (86, 82, 76)
    wet_core = (40, 48, 52)
    wet_shades = (cliff_wet, (76, 88, 92), (50, 62, 66), (86, 96, 98))

    # 1. Stratified Multi-Layer Sea-Cliff Arch, Staggered Bluff Cheeks & Wet Tidal Ledges
    for c_i, sgn_c in enumerate((-1.0, 1.0)):
        cx_b = sgn_c * 2.95
        add_box((cx_b, 2.35, 0.95), (2.36, 4.70, 3.86), hill_mortar)
        _tomb_ashlar_panel(
            add_box, "z", 2.88, 1.0, cx_b - 1.10, cx_b + 1.10, 1.15, 4.58,
            n_rows=5, n_cols=2, shades=cliff_shades, seed_tag=150 + c_i,
            gap_u=0.036, gap_y=0.030, d_out_std=0.032, d_out_boss=0.068,
        )
        _tomb_ashlar_panel(
            add_box, "x", cx_b + sgn_c * 1.18, sgn_c, -0.85, 2.75, 1.15, 4.58,
            n_rows=5, n_cols=3, shades=cliff_shades, seed_tag=152 + c_i,
            gap_u=0.036, gap_y=0.030, d_out_std=0.032, d_out_boss=0.068,
        )
        # Wave-washed dark tidal basalt base strata (textured wet-stone blocks)
        _tomb_textured_rock_slab(
            add_box, (sgn_c * 2.72, 0.56, 1.95), (2.16, 1.12, 2.30),
            wet_core, wet_shades, seed_tag=170 + c_i,
            rot_y=sgn_c * 8.0, faces=("+y", "+z", "+x", "-x"),
            grid_x=2, grid_y=2, grid_z=2, gap=0.032, edge_inset=0.050,
            d_out_std=0.024, d_out_boss=0.048,
        )
        # Flanking sea-cliff boulders & upper sandstone ledges (stratified rock relief)
        _tomb_textured_rock_slab(
            add_box, (sgn_c * 5.05, 1.48, 0.50), (3.10, 3.00, 4.20),
            rock_core, cliff_shades, seed_tag=174 + c_i,
            rot_y=sgn_c * 16.0, rot_z=sgn_c * -18.0,
            faces=("+y", "+z", "-z", "+x", "-x"),
            grid_x=3, grid_y=3, grid_z=4, gap=0.040, edge_inset=0.065,
            d_out_std=0.032, d_out_boss=0.068,
        )
        _tomb_textured_rock_slab(
            add_box, (sgn_c * 5.20, 2.95, 0.35), (2.20, 0.64, 3.10),
            rock_core, sand_shades, seed_tag=178 + c_i,
            rot_y=sgn_c * 16.0,
            faces=("+y", "+z", "-z", "+x", "-x"),
            grid_x=2, grid_y=1, grid_z=3, gap=0.036, edge_inset=0.050,
            d_out_std=0.026, d_out_boss=0.052,
        )
    # Stratified limestone over-arch brow & sandy dune crown
    add_box((0.0, 5.05, 0.44), (8.16, 1.65, 5.04), hill_mortar)
    _tomb_ashlar_panel(
        add_box, "z", 2.96, 1.0, -3.88, 3.88, 4.30, 5.78,
        n_rows=2, n_cols=6, shades=sand_shades, seed_tag=156,
        gap_u=0.040, gap_y=0.030, d_out_std=0.034, d_out_boss=0.072,
    )
    for b_i, sgn_b in enumerate((-1.0, 1.0)):
        _tomb_ashlar_panel(
            add_box, "x", sgn_b * 4.08, sgn_b, -1.96, 2.84, 4.30, 5.78,
            n_rows=2, n_cols=4, shades=cliff_shades, seed_tag=158 + b_i,
            gap_u=0.038, gap_y=0.030, d_out_std=0.032, d_out_boss=0.064,
        )
    _tomb_textured_rock_slab(
        add_box, (-1.55, 6.24, -0.35), (5.10, 1.18, 4.20),
        rock_core, cliff_shades, seed_tag=182,
        rot_x=14.0, rot_z=6.0,
        faces=("+y", "+z", "-z", "+x", "-x"),
        grid_x=4, grid_y=2, grid_z=3, gap=0.042, edge_inset=0.060,
        d_out_std=0.030, d_out_boss=0.064,
    )
    _tomb_textured_rock_slab(
        add_box, (1.95, 6.08, -0.65), (4.70, 1.12, 3.90),
        rock_core, sand_shades, seed_tag=184,
        rot_x=16.0, rot_z=-7.0,
        faces=("+y", "+z", "-z", "+x", "-x"),
        grid_x=4, grid_y=2, grid_z=3, gap=0.042, edge_inset=0.060,
        d_out_std=0.030, d_out_boss=0.064,
    )

    # Hanging sea-kelp drapes, calcareous barnacles & reef coral clinging to the wet cliff face
    for kx, ky, kh in ((-2.15, 4.18, 1.75), (-1.45, 4.32, 1.18), (1.50, 4.24, 1.48), (2.28, 3.96, 1.85)):
        add_box((kx, ky - kh * 0.45, 3.16), (0.26, kh, 0.10), kelp, rot_z=kx * 2.5)
    for bx, by, bz in ((-2.42, 1.25, 3.18), (2.34, 1.45, 3.16), (-3.12, 2.60, 2.98), (3.04, 2.40, 3.00)):
        add_box((bx, by, bz), (0.36, 0.32, 0.32), barnacle, rot_y=22.0)
    add_box((-3.25, 0.55, 3.45), (0.52, 0.64, 0.48), coral, rot_y=18.0)
    add_box((3.30, 0.48, 3.40), (0.44, 0.52, 0.42), (244, 168, 74), rot_y=-24.0)

    # 2. Clinker-Planked Shattered Shipwreck Prow & Curved Hull Ribs Wedged into Left Cliff Bluff!
    add_box((-4.20, 2.65, 2.45), (0.34, 3.40, 0.34), drift_dark, rot_x=18.0, rot_z=-28.0)
    add_box((-3.60, 2.95, 2.25), (0.28, 2.80, 0.28), drift_mid, rot_x=14.0, rot_z=-20.0)
    add_box((-4.70, 2.25, 2.75), (0.30, 2.50, 0.30), drift_dark, rot_x=22.0, rot_z=-34.0)
    for st_k, dy_k in enumerate((-0.26, 0.0, 0.26)):
        add_box(
            (-4.22 + st_k * 0.06, 3.42 + dy_k, 2.86),
            (1.92, 0.20, 0.14),
            drift_light if st_k % 2 == 1 else drift_mid,
            rot_y=16.0,
            rot_z=-18.0,
        )
    add_box((-4.85, 4.18, 3.08), (1.05, 0.42, 0.08), crimson, rot_y=14.0, rot_z=-10.0)

    # 3. Heavy Cross-Braced Driftwood Timber Shoring Archway & Non-Coplanar Skull-and-Cutlasses Crest
    for sx_t in (-1.0, 1.0):
        px_t = sx_t * 1.82
        add_box((px_t, 2.05, 2.74), (0.48, 4.18, 0.48), drift_mid, rot_z=sx_t * 4.0)
        add_box((px_t + sx_t * 0.14, 2.05, 2.99), (0.14, 3.96, 0.06), drift_dark, rot_z=sx_t * 4.0)
        add_box((sx_t * 1.34, 3.56, 2.74), (0.28, 1.14, 0.34), drift_dark, rot_z=sx_t * 42.0)
        add_box((sx_t * 1.78, 4.16, 3.08), (0.54, 0.56, 0.07), iron)
        add_box((sx_t * 1.78, 4.16, 3.13), (0.12, 0.12, 0.04), brass)
    add_box((0.0, 4.16, 2.74), (4.86, 0.54, 0.62), drift_dark)
    add_box((0.0, 4.46, 2.74), (5.02, 0.09, 0.68), drift_light)
    # Crossed cutlasses on distinct Z planes + layered skull crest
    add_box((0.0, 4.24, 3.09), (1.30, 0.15, 0.06), (186, 194, 204), rot_z=24.0)
    add_box((0.0, 4.24, 3.15), (1.30, 0.15, 0.06), (206, 214, 224), rot_z=-24.0)
    add_box((0.0, 4.30, 3.24), (0.46, 0.46, 0.14), bone)
    add_box((0.0, 4.06, 3.23), (0.28, 0.14, 0.09), (206, 196, 174))
    for ex_s in (-0.11, 0.11):
        add_box((ex_s, 4.32, 3.32), (0.09, 0.09, 0.04), iron)

    # Twin hanging golden ship's lanterns dangling from iron hooks
    for lx in (-1.22, 1.22):
        add_box((lx, 3.64, 3.02), (0.08, 0.52, 0.08), iron)
        add_box((lx, 3.36, 3.02), (0.42, 0.08, 0.42), brass)
        add_box((lx, 3.10, 3.02), (0.34, 0.44, 0.34), (255, 212, 92), emissive=True)
        add_box((lx, 2.86, 3.02), (0.38, 0.08, 0.38), iron)

    # 4. Deep Shadowed Sea-Cave Maw with Luminous Turquoise-Teal Tidal Shimmer
    add_box((0.0, 1.98, 2.24), (3.35, 4.00, 0.68), (10, 16, 22), emissive=True)
    add_box((0.0, 1.65, 1.90), (2.35, 3.05, 0.18), (22, 108, 126), emissive=True)
    add_box((0.0, 0.14, 2.65), (3.15, 0.12, 1.25), (34, 162, 178), emissive=True)

    # 5. Staggered Driftwood Smuggler Landing Boardwalk (recessed stringers + multi-board courses), Barrels & Anchor
    for x_js in (-0.96, 0.0, 0.96):
        add_box((x_js, 0.035, 4.16), (0.14, 0.07, 2.34), (58, 38, 24))
    board_shades = (drift_light, drift_mid, (138, 98, 64), (104, 72, 46))
    for pk in range(6):
        zc_p = 3.12 + pk * 0.41
        is_odd = (pk % 2 == 1)
        wts = ([0.5, 1.0, 1.0, 0.5] if is_odd else [1.0, 1.0, 1.0])
        x_cur = -1.38
        w_p = 2.76 / 3.0
        prev_sh = -1
        for c_i, wt in enumerate(wts):
            sw = wt * w_p
            xc_p = x_cur + 0.5 * sw
            x_cur += sw
            sh_i = (161 + pk * 7 + c_i * 11) % 4
            if c_i > 0 and sh_i == prev_sh:
                sh_i = (sh_i + 1 + ((pk + c_i) % 2)) % 4
            prev_sh = sh_i
            proud = ((pk * 3 + c_i * 5) % 4 == 1)
            yt = 0.124 if proud else 0.112
            add_box((xc_p, 0.5 * (0.065 + yt), zc_p), (max(0.12, sw - 0.024), yt - 0.065, 0.372), board_shades[sh_i])
    # Staved & hooped rum barrel stack (left)
    add_box((-2.55, 0.48, 3.45), (0.78, 0.96, 0.78), drift_mid, rot_y=20.0)
    add_box((-2.55, 0.48, 3.45), (0.74, 0.94, 0.74), drift_dark, rot_y=65.0)
    add_box((-2.55, 0.28, 3.45), (0.84, 0.09, 0.84), iron, rot_y=20.0)
    add_box((-2.55, 0.68, 3.45), (0.84, 0.09, 0.84), iron, rot_y=20.0)
    add_box((-3.25, 0.44, 3.95), (0.72, 0.88, 0.72), drift_dark, rot_y=-14.0)
    add_box((-3.25, 0.26, 3.95), (0.78, 0.08, 0.78), iron, rot_y=-14.0)
    add_box((-3.25, 0.62, 3.95), (0.78, 0.08, 0.78), iron, rot_y=-14.0)
    # Framed contraband crate stack + rusted anchor leaning on right
    add_box((2.55, 0.42, 3.45), (0.90, 0.84, 0.90), drift_mid, rot_y=-22.0)
    add_box((2.55, 0.815, 3.45), (0.94, 0.09, 0.94), drift_dark, rot_y=-22.0)
    add_box((2.55, 0.08, 3.45), (0.94, 0.09, 0.94), drift_dark, rot_y=-22.0)
    add_box((2.65, 1.14, 3.35), (0.64, 0.56, 0.64), drift_light, rot_y=12.0)
    add_box((3.55, 1.05, 3.65), (0.14, 1.85, 0.14), iron, rot_z=18.0)
    add_box((3.72, 1.68, 3.65), (0.62, 0.14, 0.12), drift_dark, rot_z=18.0)
    add_box((3.35, 0.28, 3.65), (0.88, 0.18, 0.16), iron, rot_z=18.0)


def emit_astral_realm_exterior(add_box: BoxEmitter, *, include_dynamic: bool = True) -> None:
    """Astral Realm: tiered octagonal runestone pedestal with staggered astral pavers & ashlar trim,
    glowing gold ley-lines, corner rune bollards, phantom fog gate & floating glyph monoliths."""
    stone_mortar = (42, 46, 58)
    stone_dark = (68, 72, 86)
    stone_mid = (98, 104, 120)
    stone_light = (132, 138, 156)
    stone_pale = (162, 168, 188)
    gold_astral = (250, 208, 86)

    base_shades = (stone_dark, (82, 86, 102), (56, 60, 74), stone_mid)
    mid_shades = (stone_mid, (114, 120, 138), (84, 90, 106), stone_light)
    top_shades = (stone_light, stone_pale, stone_mid, (144, 150, 170))

    # 1. Stepped 3-Tier Octagonal Runestone Pedestal with Recessed Mortar Cores, Staggered Ashlar Sides & Pavers
    add_box((0.0, 0.18, 0.0), (3.44, 0.36, 3.44), stone_mortar)
    add_box((0.0, 0.18, 0.0), (3.38, 0.32, 3.38), stone_dark, rot_y=45.0)
    for f_i, (ax_a, sgn_a) in enumerate((("z", -1.0), ("z", 1.0), ("x", -1.0), ("x", 1.0))):
        _tomb_ashlar_panel(
            add_box, ax_a, sgn_a * 1.72, sgn_a, -1.58, 1.58, 0.03, 0.33,
            n_rows=1, n_cols=5, shades=base_shades, seed_tag=170 + f_i,
            gap_u=0.026, gap_y=0.020, d_out_std=0.018, d_out_boss=0.028,
        )
    _tomb_paver_grid(add_box, -1.66, 1.66, -1.66, 1.66, 0.36, 4, 4, base_shades, seed_tag=174, gap=0.028)

    add_box((0.0, 0.56, 0.0), (2.54, 0.36, 2.54), stone_mortar)
    add_box((0.0, 0.56, 0.0), (2.48, 0.32, 2.48), stone_mid, rot_y=45.0)
    for f_i, (ax_a, sgn_a) in enumerate((("z", -1.0), ("z", 1.0), ("x", -1.0), ("x", 1.0))):
        _tomb_ashlar_panel(
            add_box, ax_a, sgn_a * 1.27, sgn_a, -1.16, 1.16, 0.41, 0.71,
            n_rows=1, n_cols=4, shades=mid_shades, seed_tag=176 + f_i,
            gap_u=0.024, gap_y=0.020, d_out_std=0.018, d_out_boss=0.028,
        )

    add_box((0.0, 0.90, 0.0), (1.88, 0.32, 1.88), stone_mortar)
    add_box((0.0, 0.90, 0.0), (1.82, 0.28, 1.82), stone_light, rot_y=45.0)
    _tomb_paver_grid(add_box, -0.88, 0.88, -0.88, 0.88, 1.06, 3, 3, top_shades, seed_tag=180, gap=0.026)
    # Glowing gold astral threshold ring & cardinal ley-line rune inlays stepped cleanly proud at y = 1.105
    add_box((0.0, 1.102, 0.0), (1.46, 0.028, 1.46), gold_astral, emissive=True)
    add_box((0.0, 1.124, 0.0), (1.16, 0.024, 1.16), stone_dark)
    add_box((0.0, 1.144, 0.0), (0.48, 0.022, 0.48), (206, 132, 255), rot_y=45.0, emissive=True)

    # 2. Four Carved Rune Corner Bollards Framing the Pedestal
    for bi, (bx_p, bz_p) in enumerate(((-1.42, -1.42), (1.42, -1.42), (-1.42, 1.42), (1.42, 1.42))):
        add_box((bx_p, 0.48, bz_p), (0.40, 0.16, 0.40), stone_dark)
        add_box((bx_p, 0.84, bz_p), (0.32, 0.56, 0.32), stone_mid)
        add_box((bx_p, 1.16, bz_p), (0.40, 0.10, 0.40), stone_pale)
        gem_c = (182, 92, 255) if bi % 2 == 0 else (255, 214, 88)
        add_box((bx_p, 0.84, bz_p), (0.35, 0.08, 0.14), gem_c, emissive=True)
        add_box((bx_p, 1.28, bz_p), (0.20, 0.16, 0.20), gem_c, rot_y=45.0, emissive=True)

    if include_dynamic:
        # Static wiki snapshot of the purple-and-gold phantom fog gate + 5 floating obsidian glyph monoliths
        add_box((0.0, 2.68, 0.08), (2.28, 3.12, 0.12), (192, 124, 255), emissive=True)
        add_box((0.0, 2.68, -0.08), (2.14, 2.98, 0.10), (252, 214, 96), emissive=True)
        add_box((0.0, 2.68, 0.0), (0.14, 2.92, 1.86), (218, 168, 255), emissive=True)
        for m_i, (m_ang_deg, m_rad, m_h, m_tilt) in enumerate((
            (-135.0, 4.4, 1.95, 11.0),
            (-72.0, 4.0, 2.35, -9.0),
            (-12.0, 4.6, 1.75, 13.0),
            (62.0, 4.2, 2.20, -12.0),
            (132.0, 4.5, 1.85, 8.0),
        )):
            mrad = math.radians(m_ang_deg)
            mx_m = math.cos(mrad) * m_rad
            mz_m = math.sin(mrad) * m_rad
            add_box((mx_m, m_h, mz_m), (0.64, 1.68, 0.56), (26, 24, 38), rot_x=m_tilt, rot_y=m_ang_deg, rot_z=-m_tilt * 0.6)
            add_box((mx_m, m_h, mz_m), (0.56, 1.60, 0.62), (38, 32, 54), rot_x=m_tilt, rot_y=m_ang_deg + 45.0, rot_z=-m_tilt * 0.6)
            add_box((mx_m, m_h + 0.88, mz_m), (0.44, 0.42, 0.40), (48, 40, 68), rot_y=m_ang_deg + 35.0)
            add_box((mx_m, m_h - 0.82, mz_m), (0.36, 0.34, 0.34), (28, 22, 42), rot_y=m_ang_deg - 25.0)
            vein_rgb = (188, 102, 255) if m_i % 2 == 0 else (250, 206, 78)
            add_box((mx_m, m_h + 0.08, mz_m), (0.76, 0.10, 0.70), vein_rgb, rot_x=m_tilt, rot_y=m_ang_deg, rot_z=-m_tilt * 0.6, emissive=True)
            add_box((mx_m, m_h - 0.34, mz_m), (0.74, 0.06, 0.68), (250, 206, 78), rot_x=m_tilt, rot_y=m_ang_deg, rot_z=-m_tilt * 0.6, emissive=True)
            add_box((mx_m, m_h + 0.36, mz_m), (0.74, 0.05, 0.68), (238, 244, 255), rot_x=m_tilt, rot_y=m_ang_deg, rot_z=-m_tilt * 0.6, emissive=True)


def emit_forsaken_chapel_exterior(add_box: BoxEmitter) -> None:
    """Forsaken Chapel: desecrated white-limestone church with staggered weathered ashlar, quoins & leaning cross."""
    limestone = (196, 198, 206)
    limestone_light = (218, 220, 228)
    limestone_mortar = (116, 118, 130)
    stone_trim = (132, 136, 148)
    stone_base = (96, 100, 112)
    plinth_mortar = (58, 60, 70)
    soot_crack = (42, 40, 48)
    dark_vine = (34, 62, 38)
    roof_slate = (36, 56, 104)
    roof_dark = (26, 38, 74)
    tarnished_gold = (176, 148, 66)
    oak_door = (58, 38, 28)
    lead = (22, 24, 32)
    shattered_void = (14, 14, 22)
    sg_sapphire = (42, 92, 192)
    sg_violet = (128, 56, 196)
    sg_ruby = (172, 42, 62)
    sg_amber = (198, 134, 48)
    dim_candle = (214, 178, 126)

    def _emit_ashlar_panel(
        axis: str,
        wall_plane: float,
        out_s: float,
        u0: float,
        u1: float,
        y0: float,
        y1: float,
        n_rows: int,
        n_cols: int,
        shades: tuple[tuple[int, int, int], tuple[int, int, int], tuple[int, int, int], tuple[int, int, int]],
        seed_tag: int,
        *,
        gap_u: float = 0.028,
        gap_y: float = 0.028,
        d_out_std: float = 0.022,
        d_out_boss: float = 0.034,
        in_l_ev: float = 0.0,
        in_l_od: float = 0.0,
        in_r_ev: float = 0.0,
        in_r_od: float = 0.0,
    ) -> None:
        row_pitch = (y1 - y0) / float(n_rows)
        blk_h = max(0.06, row_pitch - gap_y)
        for r in range(n_rows):
            yc = y0 + (r + 0.5) * row_pitch
            is_odd = (r % 2 == 1)
            ra0 = u0 + (in_l_od if is_odd else in_l_ev)
            ra1 = u1 - (in_r_od if is_odd else in_r_ev)
            span_u = ra1 - ra0
            if span_u <= 0.12:
                continue
            eff_cols = max(1, min(n_cols, int(max(1.0, round(span_u / 0.26)))))
            weights = ([0.5] + [1.0] * (eff_cols - 1) + [0.5]) if (is_odd and eff_cols > 1) else ([1.0] * eff_cols)
            pitch_u = span_u / float(eff_cols)
            u_cur = ra0
            prev_sh = -1
            for c_idx, w_col in enumerate(weights):
                seg_w = w_col * pitch_u
                blk_u = max(0.07, seg_w - gap_u)
                uc = u_cur + 0.5 * seg_w
                u_cur += seg_w
                sh_idx = (seed_tag * 13 + r * 7 + c_idx * 11) % 4
                if c_idx > 0 and sh_idx == prev_sh:
                    sh_idx = (sh_idx + 1 + ((r + c_idx) % 2)) % 4
                prev_sh = sh_idx
                bossed = ((seed_tag * 5 + r * 3 + c_idx * 7) % 4 == 2)
                d_in = 0.020 if bossed else 0.012
                d_out = d_out_boss if bossed else d_out_std
                thick = d_in + d_out
                nc = wall_plane + out_s * (0.5 * (d_out - d_in))
                if axis == "z":
                    add_box((uc, yc, nc), (blk_u, blk_h, thick), shades[sh_idx])
                else:
                    add_box((nc, yc, uc), (thick, blk_h, blk_u), shades[sh_idx])

    def _emit_quoins(
        cx_q: float,
        cz_q: float,
        sx_s: float,
        sz_s: float,
        y0: float,
        y1: float,
        n_rows: int,
        q_shades: tuple[tuple[int, int, int], ...],
        seed_tag: int = 0,
        arm_long: float = 0.34,
        arm_short: float = 0.20,
        proud: float = 0.048,
        gap_y: float = 0.028,
    ) -> None:
        row_pitch = (y1 - y0) / float(n_rows)
        qh = max(0.06, row_pitch - gap_y)
        for r in range(n_rows):
            yc = y0 + (r + 0.5) * row_pitch
            even = (r % 2 == 0)
            reach_x = arm_long if even else arm_short
            reach_z = arm_short if even else arm_long
            qx_len = reach_x + proud
            qz_len = reach_z + proud
            px = cx_q + sx_s * (proud - 0.5 * qx_len)
            pz = cz_q + sz_s * (proud - 0.5 * qz_len)
            sh_i = 2 if ((seed_tag * 7 + r * 5) % 9 == 4 and len(q_shades) > 2) else ((r + seed_tag) % 2)
            add_box((px, yc, pz), (qx_len, qh, qz_len), q_shades[sh_i])

    plinth_shades = (
        stone_base,
        (108, 112, 124),
        (84, 88, 100),
        (76, 78, 90),
    )
    nave_shades = (
        limestone,
        (210, 212, 220),
        (180, 182, 192),
        (160, 162, 174),
    )
    gable_shades = (
        limestone_light,
        (228, 230, 238),
        (202, 204, 214),
        (186, 188, 198),
    )
    nave_quoin_shades = (limestone_light, (176, 180, 190), (124, 126, 138))

    # 1. Weathered staggered cut-stone foundation plinth & cracked East-facing steps
    hx_f, hz_f = 2.90, 2.70
    add_box((0.0, 0.105, 0.0), (hx_f * 2.0, 0.53, hz_f * 2.0), plinth_mortar)
    fq_long, fq_short, fq_gap = 0.28, 0.18, 0.026
    for q_i, (sx_s, sz_s) in enumerate(((-1.0, -1.0), (-1.0, 1.0), (1.0, -1.0), (1.0, 1.0))):
        _emit_quoins(
            sx_s * hx_f, sz_s * hz_f, sx_s, sz_s, -0.08, 0.34, n_rows=2,
            q_shades=((106, 110, 122), (84, 88, 100)), seed_tag=q_i,
            arm_long=fq_long, arm_short=fq_short, proud=0.038, gap_y=fq_gap,
        )
    for z_idx, sz_s in enumerate((-1.0, 1.0)):
        _emit_ashlar_panel(
            "z", sz_s * hz_f, sz_s, -hx_f, hx_f, -0.08, 0.34, n_rows=2, n_cols=6,
            shades=plinth_shades, seed_tag=10 + z_idx, gap_u=fq_gap, gap_y=fq_gap,
            d_out_std=0.018, d_out_boss=0.028,
            in_l_ev=fq_long + fq_gap, in_l_od=fq_short + fq_gap,
            in_r_ev=fq_long + fq_gap, in_r_od=fq_short + fq_gap,
        )
    _emit_ashlar_panel(
        "x", -hx_f, -1.0, -hz_f, hz_f, -0.08, 0.34, n_rows=2, n_cols=5,
        shades=plinth_shades, seed_tag=12, gap_u=fq_gap, gap_y=fq_gap,
        d_out_std=0.018, d_out_boss=0.028,
        in_l_ev=fq_short + fq_gap, in_l_od=fq_long + fq_gap,
        in_r_ev=fq_short + fq_gap, in_r_od=fq_long + fq_gap,
    )
    _emit_ashlar_panel(
        "x", hx_f, 1.0, -hz_f, -1.64, -0.08, 0.34, n_rows=2, n_cols=2,
        shades=plinth_shades, seed_tag=13, gap_u=fq_gap, gap_y=fq_gap,
        d_out_std=0.018, d_out_boss=0.028, in_l_ev=fq_short + fq_gap, in_l_od=fq_long + fq_gap,
    )
    _emit_ashlar_panel(
        "x", hx_f, 1.0, 1.64, hz_f, -0.08, 0.34, n_rows=2, n_cols=2,
        shades=plinth_shades, seed_tag=14, gap_u=fq_gap, gap_y=fq_gap,
        d_out_std=0.018, d_out_boss=0.028, in_r_ev=fq_short + fq_gap, in_r_od=fq_long + fq_gap,
    )
    add_box((0.0, 0.44, 0.0), (5.44, 0.14, 5.04), stone_trim)
    add_box((3.28, 0.22, 0.0), (0.68, 0.32, 3.00), stone_trim)
    add_box((3.84, 0.08, 0.0), (0.44, 0.18, 3.20), limestone)

    # 2. Pale weathered limestone nave (x in [-2.40, +1.80], z in [-2.25, +2.25]) with staggered ashlar & corner quoins
    add_box((-0.30, 1.925, 0.0), (4.20, 2.83, 4.50), limestone_mortar)
    nq_long, nq_short, nq_gap = 0.34, 0.20, 0.028
    for q_idx, (px_q, sx_s) in enumerate(((-2.40, -1.0), (1.80, 1.0))):
        for z_idx, (pz_q, sz_s) in enumerate(((-2.25, -1.0), (2.25, 1.0))):
            _emit_quoins(
                px_q, pz_q, sx_s, sz_s, 0.55, 3.30, n_rows=6,
                q_shades=nave_quoin_shades, seed_tag=q_idx * 2 + z_idx + 3,
                arm_long=nq_long, arm_short=nq_short, proud=0.048, gap_y=nq_gap,
            )
    _emit_ashlar_panel(
        "z", 2.25, 1.0, -2.40, 1.80, 0.55, 3.30, n_rows=6, n_cols=5,
        shades=nave_shades, seed_tag=21, gap_u=nq_gap, gap_y=nq_gap,
        d_out_std=0.024, d_out_boss=0.036,
        in_l_ev=nq_long + nq_gap, in_l_od=nq_short + nq_gap,
        in_r_ev=nq_long + nq_gap, in_r_od=nq_short + nq_gap,
    )
    _emit_ashlar_panel(
        "z", -2.25, -1.0, -2.40, 1.80, 0.55, 3.30, n_rows=6, n_cols=5,
        shades=nave_shades, seed_tag=22, gap_u=nq_gap, gap_y=nq_gap,
        d_out_std=0.024, d_out_boss=0.036,
        in_l_ev=nq_long + nq_gap, in_l_od=nq_short + nq_gap,
        in_r_ev=nq_long + nq_gap, in_r_od=nq_short + nq_gap,
    )
    _emit_ashlar_panel(
        "x", -2.40, -1.0, -2.25, 2.25, 0.55, 3.30, n_rows=6, n_cols=5,
        shades=nave_shades, seed_tag=23, gap_u=nq_gap, gap_y=nq_gap,
        d_out_std=0.024, d_out_boss=0.036,
        in_l_ev=nq_short + nq_gap, in_l_od=nq_long + nq_gap,
        in_r_ev=nq_short + nq_gap, in_r_od=nq_long + nq_gap,
    )
    # East sanctuary front wall (+X = 1.80) flanking & topping the ajar oak double doors
    _emit_ashlar_panel(
        "x", 1.80, 1.0, -2.25, -0.82, 0.55, 3.30, n_rows=6, n_cols=2,
        shades=nave_shades, seed_tag=24, gap_u=nq_gap, gap_y=nq_gap,
        d_out_std=0.024, d_out_boss=0.036, in_l_ev=nq_short + nq_gap, in_l_od=nq_long + nq_gap,
    )
    _emit_ashlar_panel(
        "x", 1.80, 1.0, 0.82, 2.25, 0.55, 3.30, n_rows=6, n_cols=2,
        shades=nave_shades, seed_tag=25, gap_u=nq_gap, gap_y=nq_gap,
        d_out_std=0.024, d_out_boss=0.036, in_r_ev=nq_short + nq_gap, in_r_od=nq_long + nq_gap,
    )
    _emit_ashlar_panel(
        "x", 1.80, 1.0, -0.76, 0.76, 2.66, 3.30, n_rows=1, n_cols=2,
        shades=nave_shades, seed_tag=26, gap_u=nq_gap, gap_y=nq_gap,
        d_out_std=0.024, d_out_boss=0.036,
    )
    add_box((0.25, 3.46, 0.0), (5.55, 0.24, 4.95), stone_trim)

    # Dark creeping vines & scorch marks stepped cleanly proud of the ashlar relief
    add_box((-1.65, 0.90, 2.325), (1.28, 0.72, 0.06), dark_vine)
    add_box((1.05, 0.84, -2.325), (1.12, 0.62, 0.06), dark_vine)
    add_box((-2.475, 0.96, 1.15), (0.06, 0.82, 1.04), dark_vine)
    add_box((0.40, 1.62, 2.316), (0.14, 1.38, 0.044), soot_crack, rot_z=14.0)

    # 3. East Colonnade Portico (one column cracked/chipped)
    for idx_c, pz in enumerate((-1.95, -0.78, 0.78, 1.95)):
        add_box((2.58, 0.62, pz), (0.44, 0.20, 0.44), stone_trim)
        col_h = 2.08 if idx_c == 0 else 2.40
        add_box((2.58, 0.72 + col_h * 0.5, pz), (0.28, col_h, 0.28), limestone_light)
        if idx_c != 0:
            add_box((2.58, 3.23, pz), (0.46, 0.20, 0.46), stone_trim)

    # Heavy ajar sanctuary doors + one flickering lantern & one toppled lantern on the steps
    add_box((1.886, 1.56, 0.0), (0.084, 2.02, 1.56), stone_trim)
    add_box((1.950, 1.52, -0.34), (0.036, 1.92, 0.62), oak_door)
    add_box((1.995, 1.52, 0.36), (0.060, 1.92, 0.62), oak_door, rot_y=18.0)
    add_box((2.08, 2.18, 1.18), (0.22, 0.30, 0.22), dim_candle, emissive=True)
    add_box((3.36, 0.50, -1.16), (0.30, 0.20, 0.22), soot_crack, rot_y=28.0, rot_z=78.0)

    # 4. Cracked exterior stained-glass lancets stepped cleanly proud (+0.044..+0.184u) of the limestone ashlar
    cracked_grid = [
        [sg_sapphire, shattered_void, sg_violet],
        [shattered_void, sg_amber, sg_sapphire],
        [sg_ruby, shattered_void, shattered_void],
        [sg_violet, sg_ruby, sg_sapphire],
    ]
    for side_z in (-2.25, 2.25):
        out_s = -1.0 if side_z < 0 else 1.0
        for wx in (-1.35, 0.45):
            add_box((wx, 2.02, side_z + out_s * 0.080), (0.92, 1.52, 0.072), stone_trim)
            add_box((wx, 2.02, side_z + out_s * 0.138), (0.72, 1.32, 0.028), lead)
            for r_i, row in enumerate(cracked_grid):
                py = 2.02 + 0.46 - r_i * 0.31
                for c_i, rgb in enumerate(row):
                    px_l = wx - 0.21 + c_i * 0.21
                    z_p = side_z + out_s * 0.168
                    if rgb == shattered_void:
                        add_box((px_l, py, z_p), (0.17, 0.26, 0.020), shattered_void)
                    else:
                        add_box((px_l, py, z_p), (0.17, 0.26, 0.020), rgb, emissive=True)

    # Shattered West rear sanctuary window matching the desecrated altar end
    add_box((-2.480, 2.04, 0.0), (0.072, 1.56, 1.12), stone_trim)
    add_box((-2.538, 2.04, 0.0), (0.028, 1.36, 0.90), lead)
    for r_i, row in enumerate(cracked_grid):
        py = 2.04 + 0.46 - r_i * 0.31
        for c_i, rgb in enumerate(row):
            pz_l = -0.26 + c_i * 0.26
            if rgb == shattered_void:
                add_box((-2.568, py, pz_l), (0.020, 0.26, 0.21), shattered_void)
            else:
                add_box((-2.568, py, pz_l), (0.020, 0.26, 0.21), rgb, emissive=True)

    # 5. Darkened slate gable roof + textured East/West pediment gables + quoined bell-spire & leaning cross
    roof_tiers = [
        (3.74, 5.9, 0.36, 5.3, roof_dark),
        (4.08, 5.8, 0.36, 4.3, roof_slate),
        (4.42, 5.7, 0.36, 3.2, roof_dark),
        (4.76, 5.6, 0.34, 2.1, roof_slate),
        (5.06, 5.5, 0.30, 1.0, roof_dark),
    ]
    for ry, rx, rh, rz, rcol in roof_tiers:
        add_box((0.20, ry, 0.0), (rx, rh, rz), rcol)
    for g_idx, (gx_p, dir_gx) in enumerate(((2.76, 1.0), (-2.36, -1.0))):
        w_pl_g = gx_p + dir_gx * 0.08
        for t_i, (gy0, gy1, gz_span, g_cols) in enumerate((
            (3.62, 4.24, 3.56, 4),
            (4.26, 4.82, 2.00, 3),
        )):
            add_box((gx_p, (gy0 + gy1) * 0.5, 0.0), (0.16, gy1 - gy0, gz_span), limestone_mortar)
            _emit_ashlar_panel(
                "x", w_pl_g, dir_gx, -gz_span * 0.5 + 0.04, gz_span * 0.5 - 0.04, gy0 + 0.02, gy1 - 0.02,
                n_rows=1, n_cols=g_cols, shades=gable_shades, seed_tag=40 + g_idx * 3 + t_i,
                gap_u=0.024, gap_y=0.018, d_out_std=0.016, d_out_boss=0.024,
            )

    # Quoined weathered-limestone bell-spire + leaning tarnished cross
    add_box((0.20, 5.74, 0.0), (1.12, 1.12, 1.12), limestone_mortar)
    for q_idx, (sx_b, sz_b) in enumerate(((-1.0, -1.0), (-1.0, 1.0), (1.0, -1.0), (1.0, 1.0))):
        _emit_quoins(
            0.20 + sx_b * 0.56, sz_b * 0.56, sx_b, sz_b, 5.22, 6.26, n_rows=3,
            q_shades=nave_quoin_shades, seed_tag=50 + q_idx,
            arm_long=0.22, arm_short=0.15, proud=0.036, gap_y=0.024,
        )
    add_box((0.20, 5.74, 0.0), (1.22, 0.48, 0.48), lead)
    add_box((0.20, 5.74, 0.0), (0.48, 0.48, 1.22), lead)
    add_box((0.20, 6.36, 0.0), (1.24, 0.12, 1.24), stone_trim)
    add_box((0.20, 6.68, 0.0), (0.88, 0.52, 0.88), roof_slate)
    add_box((0.20, 7.18, 0.0), (0.48, 0.54, 0.48), roof_dark)
    add_box((0.26, 7.72, 0.0), (0.12, 0.78, 0.12), tarnished_gold, rot_z=-20.0)
    add_box((0.30, 7.82, 0.0), (0.12, 0.12, 0.52), tarnished_gold, rot_z=-20.0)


def emit_valor_exterior(add_box: BoxEmitter) -> None:
    """Valor: lone sun-gilded Gothic cathedral spire on the high Alpine Peaks ridge (faces -X West)."""
    ivory_core = (198, 180, 148)
    ivory_stone = (226, 210, 178)
    ivory_sun = (244, 226, 186)
    ivory_gold = (232, 198, 126)
    gold_trim = (218, 176, 84)
    plinth_stone = (162, 150, 132)
    plinth_cap = (212, 196, 166)
    slate_mid = (98, 96, 106)
    slate_dark = (72, 70, 80)
    arch_void = (24, 20, 18)
    sun_glow = (255, 212, 118)
    sun_core = (255, 238, 176)

    # 1. Deep-seated ivory plinth foundation & westward (-X) approach stairs (walkable deck)
    add_box((0.0, -0.45, 0.0), (6.60, 1.80, 7.60), plinth_stone)
    add_box((0.0, 0.51, 0.0), (6.76, 0.12, 7.76), plinth_cap)
    # Three stepped approach stairs on -X leading up to the grand portal (cleanly butted in X)
    add_box((-3.72, 0.21, 0.0), (0.84, 0.42, 3.20), ivory_stone)
    add_box((-4.46, 0.14, 0.0), (0.64, 0.28, 3.44), ivory_sun)
    add_box((-5.09, 0.07, 0.0), (0.62, 0.14, 3.68), plinth_cap)
    # Flanking stair balustrades
    for sgn in (-1.0, 1.0):
        add_box((-4.22, 0.56, sgn * 1.84), (1.76, 0.62, 0.28), ivory_stone)
        add_box((-4.22, 0.91, sgn * 1.84), (1.84, 0.08, 0.34), gold_trim)
        add_box((-5.16, 0.62, sgn * 1.84), (0.34, 0.88, 0.36), ivory_sun)
        add_box((-5.16, 1.12, sgn * 1.84), (0.22, 0.16, 0.22), gold_trim)

    # 2. Lower Cathedral Nave & Front Westwork (y = 0.57 .. 6.95)
    # Main nave body (seated slightly inside plinth cap)
    add_box((0.10, 3.72, 0.0), (5.60, 6.38, 5.40), ivory_core)
    # Lower dado band & upper cornice molding
    add_box((0.10, 1.06, 0.0), (5.72, 0.98, 5.52), ivory_stone)
    add_box((0.10, 6.98, 0.0), (5.84, 0.18, 5.64), gold_trim)
    # Side-wall vertical buttress pilasters & tall glowing lancet windows on +/-Z and +X rear apse
    for sgn in (-1.0, 1.0):
        sz_wall = sgn * 2.74
        for bx in (-2.05, -0.65, 0.75, 2.15):
            add_box((bx, 3.74, sgn * 2.86), (0.36, 6.26, 0.28), ivory_sun)
            add_box((bx, 7.18, sgn * 2.86), (0.28, 0.42, 0.24), slate_dark)
            add_box((bx, 7.50, sgn * 2.86), (0.12, 0.26, 0.12), gold_trim)
        for wx in (-1.35, 0.05, 1.45):
            add_box((wx, 3.95, sz_wall + sgn * 0.04), (0.76, 3.30, 0.10), ivory_gold)
            add_box((wx, 3.95, sz_wall + sgn * 0.10), (0.50, 2.94, 0.04), arch_void)
            add_box((wx, 3.95, sz_wall + sgn * 0.13), (0.38, 2.74, 0.03), sun_glow, emissive=True)
            add_box((wx, 3.95, sz_wall + sgn * 0.16), (0.06, 2.74, 0.03), ivory_gold)
    # Rear (+X) sanctuary lancets
    for wz in (-1.20, 0.0, 1.20):
        lh = 3.60 if wz == 0.0 else 2.80
        add_box((2.94, 3.95, wz), (0.10, lh + 0.34, 0.72), ivory_gold)
        add_box((3.00, 3.95, wz), (0.04, lh, 0.48), arch_void)
        add_box((3.03, 3.95, wz), (0.03, lh - 0.18, 0.36), sun_glow, emissive=True)

    # 3. Four Slender Corner Turrets framing the lower nave
    for tx, tz in ((-2.76, -2.76), (-2.76, 2.76), (2.94, -2.76), (2.94, 2.76)):
        add_box((tx, 4.26, tz), (0.94, 7.54, 0.94), ivory_stone)
        add_box((tx, 8.10, tz), (1.06, 0.16, 1.06), gold_trim)
        add_box((tx, 8.58, tz), (0.76, 0.80, 0.76), slate_mid)
        add_box((tx, 9.26, tz), (0.48, 0.56, 0.48), slate_dark)
        add_box((tx, 9.76, tz), (0.22, 0.44, 0.22), slate_mid)
        add_box((tx, 10.14, tz), (0.08, 0.34, 0.08), gold_trim)

    # 4. Grand West (-X) Front Facade: Pointed Portal, Rose Window & Upper Lancet Gable
    # Projecting front portal bay (x = -2.70..-3.28)
    add_box((-2.98, 4.06, 0.0), (0.58, 6.94, 4.24), ivory_sun)
    # Flanking portal piers
    for sgn in (-1.0, 1.0):
        add_box((-3.24, 2.25, sgn * 1.48), (0.42, 3.36, 0.72), ivory_gold)
        add_box((-3.24, 4.02, sgn * 1.48), (0.48, 0.16, 0.80), gold_trim)
    # Deep pointed doorway recess & glowing inner threshold
    add_box((-3.29, 1.98, 0.0), (0.14, 2.82, 2.18), ivory_gold)
    add_box((-3.36, 1.92, 0.0), (0.06, 2.66, 1.80), arch_void)
    add_box((-3.40, 1.88, 0.0), (0.04, 2.48, 1.56), (34, 26, 20))
    # Subtle warm golden spill inside the open arch threshold
    add_box((-3.44, 0.72, 0.0), (0.02, 0.26, 1.48), sun_glow, emissive=True)
    # Stepped pointed Gothic gable pediment over doorway
    add_box((-3.34, 3.46, 0.0), (0.24, 0.26, 2.24), ivory_gold)
    add_box((-3.34, 3.72, 0.0), (0.24, 0.26, 1.56), ivory_sun)
    add_box((-3.34, 3.96, 0.0), (0.24, 0.22, 0.88), gold_trim)
    add_box((-3.34, 4.18, 0.0), (0.16, 0.24, 0.24), gold_trim)

    # Grand Gothic Rose Window centered at y = 5.50 on -X facade (12-petal cathedral wheel)
    ry_rose = 5.50
    amber_glass = (238, 168, 62)
    # 1. Carved 12-sided outer stone surround ring (R = 0.88..1.10, embedded cleanly into -3.27 wall)
    for i in range(12):
        ang_deg = i * 30.0
        ang = math.radians(ang_deg)
        cy = ry_rose + 0.99 * math.cos(ang)
        cz = 0.99 * math.sin(ang)
        cx = -3.360 - (0.008 if (i % 2) else 0.0)
        add_box((cx, cy, cz), (0.24, 0.22, 0.590), ivory_gold, rot_x=ang_deg)
    # 2. Recessed dark stone cavity & two-tone stained glass (exact 12-gon from 6 rotated slabs)
    for i in range(6):
        ang_deg = i * 30.0
        add_box((-3.290 - i * 0.008, ry_rose, 0.0), (0.014, 1.739, 0.466), arch_void, rot_x=ang_deg)
        add_box((-3.354 - i * 0.008, ry_rose, 0.0), (0.014, 1.623, 0.435), amber_glass, rot_x=ang_deg, emissive=True)
        add_box((-3.418 - i * 0.008, ry_rose, 0.0), (0.014, 0.966, 0.259), sun_glow, rot_x=ang_deg, emissive=True)
    # 3. Twelve radial Gothic wheel spokes (cardinal cross in gold, diagonals in gilded ivory)
    for i in range(6):
        ang_deg = i * 30.0
        is_cardinal = i in (0, 3)
        spoke_w = 0.072 if is_cardinal else 0.044
        spoke_col = gold_trim if is_cardinal else ivory_gold
        add_box((-3.480 - i * 0.008, ry_rose, 0.0), (0.036, 1.78, spoke_w), spoke_col, rot_x=ang_deg)
    # 4. Concentric mid-wheel tracery ring (R = 0.50) & outer gilded inner-bevel lip (R = 0.89)
    for i in range(12):
        ang_deg = i * 30.0
        ang = math.radians(ang_deg)
        stagger = 0.008 if (i % 2) else 0.0
        add_box(
            (-3.532 - stagger, ry_rose + 0.50 * math.cos(ang), 0.50 * math.sin(ang)),
            (0.044, 0.076, 0.288),
            gold_trim,
            rot_x=ang_deg,
        )
        add_box(
            (-3.496 - stagger, ry_rose + 0.89 * math.cos(ang), 0.89 * math.sin(ang)),
            (0.088, 0.072, 0.496),
            gold_trim,
            rot_x=ang_deg,
        )
    # 5. Central 8-sided gilded rosette hub & glowing sun-core eye
    add_box((-3.576, ry_rose, 0.0), (0.016, 0.32, 0.32), sun_core, emissive=True)
    add_box((-3.586, ry_rose, 0.0), (0.016, 0.32, 0.32), sun_core, rot_x=45.0, emissive=True)
    for i in range(8):
        ang_deg = i * 45.0
        ang = math.radians(ang_deg)
        stagger = 0.008 if (i % 2) else 0.0
        add_box(
            (-3.590 - stagger, ry_rose + 0.21 * math.cos(ang), 0.21 * math.sin(ang)),
            (0.048, 0.074, 0.204),
            gold_trim,
            rot_x=ang_deg,
        )
    add_box((-3.618, ry_rose, 0.0), (0.020, 0.09, 0.09), gold_trim, rot_x=45.0)

    # Upper front gallery & steeply gabled cathedral crown above rose window (y = 6.95..9.45)
    add_box((-2.88, 7.82, 0.0), (0.68, 1.76, 3.68), ivory_stone)
    for lz in (-1.08, -0.36, 0.36, 1.08):
        add_box((-3.25, 7.82, lz), (0.06, 1.24, 0.40), arch_void)
        add_box((-3.29, 7.82, lz), (0.03, 1.08, 0.28), sun_glow, emissive=True)
    # Stepped front gable cresting
    for gi, (gy, gz_w, gcol) in enumerate((
        (8.84, 3.40, ivory_sun),
        (9.12, 2.52, ivory_gold),
        (9.38, 1.62, ivory_sun),
        (9.62, 0.78, gold_trim),
    )):
        add_box((-2.88, gy, 0.0), (0.58 - gi * 0.04, 0.28, gz_w), gcol)
    # Pitched slate nave roof behind front gable (stepped ridge along X)
    for ri, (ry, rz, rcol) in enumerate((
        (7.24, 5.10, slate_dark),
        (7.58, 4.18, slate_mid),
        (7.92, 3.24, slate_dark),
        (8.26, 2.30, slate_mid),
        (8.56, 1.36, slate_dark),
    )):
        add_box((0.26, ry, 0.0), (5.24 - ri * 0.04, 0.34, rz), rcol)

    # 5. Sweeping Flying Buttresses (outer piers on +/-Z with 3 tiers of arched flyers)
    for sgn in (-1.0, 1.0):
        pier_z = sgn * 4.25
        for bx in (-1.25, 1.15):
            # Detached outer buttress pier + pinnacle
            add_box((bx, 4.40, pier_z), (0.68, 7.70, 0.74), ivory_stone)
            add_box((bx, 8.34, pier_z), (0.78, 0.16, 0.84), gold_trim)
            add_box((bx, 8.86, pier_z), (0.54, 0.88, 0.56), slate_dark)
            add_box((bx, 9.52, pier_z), (0.28, 0.46, 0.30), slate_mid)
            add_box((bx, 9.90, pier_z), (0.10, 0.32, 0.10), gold_trim)
            # 3 stepped flying-buttress struts leaning inward UP from outer pier to central tower
            # (rot_x > 0 lifts -Z UP / drops +Z DOWN; so +Z pier uses +angle, -Z pier uses -angle)
            for fi, (fy, fz_c, flen, fang) in enumerate((
                (5.85, sgn * 3.32, 2.20, sgn * 26.0),
                (8.35, sgn * 2.98, 2.65, sgn * 30.0),
                (10.85, sgn * 2.52, 2.40, sgn * 34.0),
            )):
                add_box((bx, fy, fz_c), (0.34 - fi * 0.03, 0.30, flen), ivory_sun, rot_x=fang)
                add_box((bx, fy + 0.18, fz_c), (0.24 - fi * 0.02, 0.08, flen - 0.12), gold_trim, rot_x=fang)

    # 6. Mid-Tower Belfry & Arcaded Gallery (y = 8.4 .. 12.8)
    add_box((0.0, 10.55, 0.0), (3.44, 4.30, 3.44), ivory_stone)
    add_box((0.0, 8.54, 0.0), (3.64, 0.20, 3.64), gold_trim)
    add_box((0.0, 12.78, 0.0), (3.68, 0.22, 3.68), gold_trim)
    # Arcaded belfry lancets on all 4 faces
    for u in (-0.96, -0.32, 0.32, 0.96):
        for sgn in (-1.0, 1.0):
            add_box((sgn * 1.75, 10.35, u), (0.06, 1.92, 0.36), arch_void)
            add_box((sgn * 1.79, 10.35, u), (0.03, 1.72, 0.24), sun_glow, emissive=True)
            add_box((u, 10.35, sgn * 1.75), (0.36, 1.92, 0.06), arch_void)
            add_box((u, 10.35, sgn * 1.79), (0.24, 1.72, 0.03), sun_glow, emissive=True)
    # Decorative dark medallion & gilded gable on -X and +X belfry faces
    for sgn in (-1.0, 1.0):
        add_box((sgn * 1.80, 11.92, 0.0), (0.12, 0.78, 0.78), gold_trim, rot_x=45.0)
        add_box((sgn * 1.87, 11.92, 0.0), (0.06, 0.54, 0.54), arch_void, rot_x=45.0)
    # 4 mid-tower corner pinnacles rising around the lantern base
    for px in (-1.68, 1.68):
        for pz in (-1.68, 1.68):
            add_box((px, 11.60, pz), (0.56, 3.40, 0.56), ivory_sun)
            add_box((px, 13.40, pz), (0.64, 0.14, 0.64), gold_trim)
            add_box((px, 13.94, pz), (0.44, 0.94, 0.44), slate_dark)
            add_box((px, 14.62, pz), (0.22, 0.46, 0.22), slate_mid)
            add_box((px, 15.02, pz), (0.08, 0.36, 0.08), gold_trim)

    # 7. Upper Gothic Lantern Spire (y = 12.88 .. 16.50)
    add_box((0.0, 14.68, 0.0), (2.24, 3.60, 2.24), ivory_sun)
    add_box((0.0, 16.54, 0.0), (2.42, 0.18, 2.42), gold_trim)
    # Tall glowing golden lantern windows on all 4 sides
    for sgn in (-1.0, 1.0):
        add_box((sgn * 1.15, 14.68, 0.0), (0.06, 2.50, 0.86), arch_void)
        add_box((sgn * 1.19, 14.68, 0.0), (0.03, 2.28, 0.66), sun_core, emissive=True)
        add_box((sgn * 1.22, 14.68, 0.0), (0.03, 2.28, 0.08), gold_trim)
        add_box((0.0, 14.68, sgn * 1.15), (0.86, 2.50, 0.06), arch_void)
        add_box((0.0, 14.68, sgn * 1.19), (0.66, 2.28, 0.03), sun_core, emissive=True)
        add_box((0.0, 14.68, sgn * 1.22), (0.08, 2.28, 0.03), gold_trim)
    # 4 slender upper corner needle turrets
    for px in (-1.12, 1.12):
        for pz in (-1.12, 1.12):
            add_box((px, 15.10, pz), (0.38, 3.10, 0.38), ivory_gold)
            add_box((px, 17.04, pz), (0.30, 0.82, 0.30), slate_dark)
            add_box((px, 17.64, pz), (0.14, 0.44, 0.14), slate_mid)
            add_box((px, 17.98, pz), (0.06, 0.28, 0.06), gold_trim)

    # 8. Crowning Tapered Slate Needle Spire & Golden Finial (y = 16.63 .. 20.6)
    spire_tiers = (
        (17.04, 1.96, 0.82, slate_dark),
        (17.78, 1.50, 0.72, slate_mid),
        (18.44, 1.08, 0.64, slate_dark),
        (19.02, 0.70, 0.56, slate_mid),
        (19.52, 0.38, 0.48, slate_dark),
        (19.94, 0.18, 0.38, gold_trim),
        (20.38, 0.08, 0.52, gold_trim),
    )
    for sy, sw, sh, scol in spire_tiers:
        add_box((0.0, sy, 0.0), (sw, sh, sw), scol)


TOMB_EXTERIOR_BUILDERS: dict[str, Callable[..., None]] = {
    "sun_tomb": emit_sun_tomb_exterior,
    "echoing_caverns": emit_echoing_caverns_exterior,
    "the_ossuary": emit_ossuary_exterior,
    "shattered_keep": emit_shattered_keep_exterior,
    "smugglers_grotto": emit_smugglers_grotto_exterior,
    "astral_realm": emit_astral_realm_exterior,
    "forsaken_chapel": emit_forsaken_chapel_exterior,
    "valor": emit_valor_exterior,
}
